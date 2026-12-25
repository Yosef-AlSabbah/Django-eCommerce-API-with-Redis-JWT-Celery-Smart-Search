from django.db import IntegrityError
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from payment.services import PaymentError, record_refund

from .models import Order
from .permissions import IsAdminOrOwner
from .serializers import (
    CancelOrderSerializer,
    OrderCreateSerializer,
    OrderSerializer,
    OrderUpdateSerializer,
    RefundSerializer,
)
from .services import cancel_order, delete_order

MAX_KEY_LENGTH = 100


@extend_schema_view(
    list=extend_schema(
        operation_id="order_list",
        description="List orders. Non-staff users see only their orders.",
        tags=["Orders"],
    ),
    retrieve=extend_schema(
        operation_id="order_retrieve",
        description="Retrieve an order by its ID.",
        tags=["Orders"],
    ),
    create=extend_schema(
        operation_id="order_create",
        description="Create an order from the user's cart.",
        tags=["Orders"],
        responses={
            201: OpenApiResponse(response=OrderSerializer, description="Order created successfully."),
            400: OpenApiResponse(description="Bad request (e.g., empty cart, invalid address or coupon)."),
        },
    ),
    # Staff-only actions
    update=extend_schema(
        operation_id="order_update", description="Update an order. Admin access required.", tags=["Orders"]
    ),
    partial_update=extend_schema(
        operation_id="order_partial_update",
        description="Partially update an order. Admin access required.",
        tags=["Orders"],
    ),
    destroy=extend_schema(
        operation_id="order_destroy", description="Delete an order. Admin access required.", tags=["Orders"]
    ),
)
class OrderViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing orders.
    - Users can create, list, and retrieve their own orders.
    - Staff users have full CRUD permissions.
    """

    queryset = Order.objects.select_related('user', 'address', 'coupon').prefetch_related('items__product', 'history')

    def get_serializer_class(self):
        """
        Return the appropriate serializer class based on the action.
        """
        if self.action == 'create':
            return OrderCreateSerializer
        if self.action in ['update', 'partial_update']:
            return OrderUpdateSerializer
        return OrderSerializer

    def get_permissions(self):
        """
        Instantiates and returns the list of permissions that this view requires.
        - 'create', 'list', 'retrieve': Must be authenticated and either owner or admin.
        - 'update', 'partial_update', 'destroy', 'refund': Must be an admin user.
        """
        if self.action in ['update', 'partial_update', 'destroy', 'refund']:
            permission_classes = [IsAdminUser]
        else:
            permission_classes = [IsAuthenticated, IsAdminOrOwner]
        return [permission() for permission in permission_classes]

    def get_queryset(self):
        """
        Filter orders to only show the user's own orders unless they are staff.
        """
        qs = super().get_queryset()
        if not self.request.user.is_staff:
            return qs.filter(user=self.request.user)
        return qs

    def create(self, request, *args, **kwargs):
        """
        Create an order from the cart.

        Clients should send an `Idempotency-Key` header with a new random value for every checkout. If
        they repeat a request because the answer was lost, they get the same order and not a second one.
        """
        key = request.headers.get('Idempotency-Key') or None
        if key and len(key) > MAX_KEY_LENGTH:
            raise ValidationError(f'The Idempotency-Key can have up to {MAX_KEY_LENGTH} characters.')

        order = self.find_order(key)
        if order is None:
            try:
                serializer = self.get_serializer(data=request.data)
                serializer.is_valid(raise_exception=True)
                order = serializer.save(idempotency_key=key)
            except (IntegrityError, ValidationError):
                # The same request may have been running at the same time, and finished first.
                order = self.find_order(key)
                if order is None:
                    raise
        return self.respond(order, status.HTTP_201_CREATED)

    def find_order(self, key):
        return Order.objects.filter(user=self.request.user, idempotency_key=key).first() if key else None

    def respond(self, order, status_code=status.HTTP_200_OK):
        order = self.queryset.get(pk=order.pk)
        return Response(OrderSerializer(order, context=self.get_serializer_context()).data, status=status_code)

    def perform_destroy(self, order):
        delete_order(order)

    @extend_schema(
        operation_id='order_cancel',
        description='Cancel an order. Customers can do this until the order is prepared for shipping.',
        tags=['Orders'],
        request=CancelOrderSerializer,
        responses={200: OrderSerializer, 400: OpenApiResponse(description='It is too late to cancel.')},
    )
    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        serializer = CancelOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = cancel_order(self.get_object().pk, user=request.user, note=serializer.validated_data['reason'])
        return self.respond(order)

    @extend_schema(
        operation_id='order_refund',
        description='Record money that was sent back to the customer. For staff. No money is transferred.',
        tags=['Orders'],
        request=RefundSerializer,
        responses={200: OrderSerializer, 400: OpenApiResponse(description='There is not that much to refund.')},
    )
    @action(detail=True, methods=['post'])
    def refund(self, request, pk=None):
        serializer = RefundSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = self.get_object()
        try:
            record_refund(order.pk, user=request.user, **serializer.validated_data)
        except PaymentError as error:
            raise ValidationError(error.message) from error
        return self.respond(order)
