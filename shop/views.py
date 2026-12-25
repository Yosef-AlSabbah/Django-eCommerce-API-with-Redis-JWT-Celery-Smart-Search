from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.response import Response

from cart.cart import Cart
from ecommerce_api.core.mixins import PaginationMixin
from ecommerce_api.core.permissions import IsOwnerOrStaff
from orders.models import Order
from shop.filters import InStockFilterBackend, ProductFilter, ProductSearchFilterBackend

from .models import Category, Product, Review, WishlistItem
from .recommender import Recommender
from .serializers import (
    CategorySerializer,
    ProductDetailSerializer,
    ProductSerializer,
    ReviewSerializer,
    WishlistItemSerializer,
)


@extend_schema(parameters=[OpenApiParameter('product_slug', str, OpenApiParameter.PATH)])
@extend_schema_view(
    retrieve=extend_schema(
        operation_id="review_retrieve",
        description="Retrieve a specific review by ID.",
        tags=["Reviews"],
        responses={
            200: OpenApiResponse(description="Review retrieved successfully."),
            401: OpenApiResponse(description="Authentication required."),
            403: OpenApiResponse(description="Permission denied."),
            404: OpenApiResponse(description="Review not found."),
        },
    ),
    list=extend_schema(
        operation_id="review_list",
        description="List all reviews for a product.",
        tags=["Reviews"],
        responses={200: OpenApiResponse(description="Reviews retrieved successfully.")},
    ),
    create=extend_schema(
        operation_id="review_create",
        description="Create a new review for a product. Requires authentication.",
        tags=["Reviews"],
        responses={
            201: OpenApiResponse(description="Review created successfully."),
            400: OpenApiResponse(description="Invalid input data."),
            401: OpenApiResponse(description="Authentication required."),
        },
    ),
    update=extend_schema(
        operation_id="review_update",
        description="Update an existing review. Only the review owner can update.",
        tags=["Reviews"],
        responses={
            200: OpenApiResponse(description="Review updated successfully."),
            400: OpenApiResponse(description="Invalid input data."),
            401: OpenApiResponse(description="Authentication required."),
            403: OpenApiResponse(description="Permission denied."),
            404: OpenApiResponse(description="Review not found."),
        },
    ),
    partial_update=extend_schema(
        operation_id="review_partial_update",
        description="Partially update an existing review. Only the review owner can update.",
        tags=["Reviews"],
        responses={
            200: OpenApiResponse(description="Review updated successfully."),
            400: OpenApiResponse(description="Invalid input data."),
            401: OpenApiResponse(description="Authentication required."),
            403: OpenApiResponse(description="Permission denied."),
            404: OpenApiResponse(description="Review not found."),
        },
    ),
    destroy=extend_schema(
        operation_id="review_destroy",
        description="Delete a review. Only the review owner can delete.",
        tags=["Reviews"],
        responses={
            204: OpenApiResponse(description="Review deleted successfully."),
            401: OpenApiResponse(description="Authentication required."),
            403: OpenApiResponse(description="Permission denied."),
            404: OpenApiResponse(description="Review not found."),
        },
    ),
)
class ReviewViewSet(viewsets.ModelViewSet):
    """
    API endpoint for creating, updating, deleting, and listing reviews for a specific product.
    Only authenticated users can create reviews. Only the review owner or a staff member can delete reviews.
    Only the review owner can update reviews. Users can only leave one review per product, and only for
    products they have purchased.
    """

    serializer_class = ReviewSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_permissions(self):
        if self.action in ['update', 'partial_update', 'destroy']:
            self.permission_classes = [IsOwnerOrStaff]
        return super().get_permissions()

    def get_queryset(self):
        return Review.objects.filter(product__slug=self.kwargs.get('product_slug')).select_related('user')

    def perform_create(self, serializer):
        product = get_object_or_404(Product, slug=self.kwargs['product_slug'])
        user = self.request.user
        if not product.order_items.filter(order__user=user, order__status__in=Order.PAID_STATUSES).exists():
            raise PermissionDenied("You can only review products you have purchased and paid for.")
        if product.reviews.filter(user=user).exists():
            raise ValidationError("You have already reviewed this product. You can edit your review.")
        serializer.save(product=product, user=user)


@extend_schema_view(
    list=extend_schema(
        operation_id=r"product\_list",
        description=r"List all products with filtering, ordering, and search. Sold-out products are left out.",
        tags=[r"Products"],
        parameters=[
            OpenApiParameter(name=r"tag", description=r"Filter products by tag slug", required=False, type=str),
            OpenApiParameter(
                name=r"category", description=r"Filter products by category slug", required=False, type=str
            ),
        ],
        examples=[
            OpenApiExample(
                r"Example response",
                value={
                    "count": 100,
                    "next": r"http://api.example.com/products/?page=2",
                    "previous": None,
                    "results": [
                        {"id": 1, "name": "Sample Product", "price": "19.99", "stock": 50, "slug": "sample-product"}
                    ],
                },
            )
        ],
    ),
    retrieve=extend_schema(
        operation_id=r"product\_retrieve",
        description=r"Retrieve a single product by slug.",
        tags=[r"Products"],
        responses={
            200: OpenApiResponse(description=r"Product details retrieved successfully."),
            404: OpenApiResponse(description=r"Product not found."),
        },
    ),
    create=extend_schema(
        operation_id=r"product\_create",
        description=r"Create a new product. Requires authentication and ownership/staff status.",
        tags=[r"Products"],
        responses={
            201: OpenApiResponse(description=r"Product created successfully."),
            400: OpenApiResponse(description=r"Invalid input data."),
            401: OpenApiResponse(description=r"Authentication required."),
            403: OpenApiResponse(description=r"Permission denied - must be owner or staff."),
        },
    ),
    update=extend_schema(
        operation_id=r"product\_update",
        description=r"Update an existing product. Requires ownership or staff status.",
        tags=[r"Products"],
        responses={
            200: OpenApiResponse(description=r"Product updated successfully."),
            400: OpenApiResponse(description=r"Invalid input data."),
            401: OpenApiResponse(description=r"Authentication required."),
            403: OpenApiResponse(description=r"Permission denied - must be owner or staff."),
            404: OpenApiResponse(description=r"Product not found."),
        },
    ),
    partial_update=extend_schema(
        operation_id=r"product\_partial\_update",
        description=r"Partially update an existing product. Requires ownership or staff status.",
        tags=[r"Products"],
        responses={
            200: OpenApiResponse(description=r"Product updated successfully."),
            400: OpenApiResponse(description=r"Invalid input data."),
            401: OpenApiResponse(description=r"Authentication required."),
            403: OpenApiResponse(description=r"Permission denied - must be owner or staff."),
            404: OpenApiResponse(description=r"Product not found."),
        },
    ),
    destroy=extend_schema(
        operation_id=r"product\_destroy",
        description=r"Delete a product. Requires ownership or staff status.",
        tags=[r"Products"],
        responses={
            204: OpenApiResponse(description=r"Product deleted successfully."),
            401: OpenApiResponse(description=r"Authentication required."),
            403: OpenApiResponse(description=r"Permission denied - must be owner or staff."),
            404: OpenApiResponse(description=r"Product not found."),
        },
    ),
    list_user_products=extend_schema(
        operation_id=r"product\_list\_user",
        description=r"List products belonging to the authenticated user or a specified user by username.",
        tags=[r"Products"],
        parameters=[
            OpenApiParameter(
                name="username",
                description="Filter products by the username of the user. Optional.",
                required=False,
                type=str,
            ),
        ],
        responses={
            200: OpenApiResponse(description=r"User products retrieved successfully."),
            401: OpenApiResponse(description=r"Authentication required."),
        },
    ),
)
class ProductViewSet(PaginationMixin, viewsets.ModelViewSet):
    """
    API endpoint for managing products.
    Supports listing, retrieving, creating, updating, and deleting products.
    Includes filtering, ordering, and recommendations.
    """

    queryset = Product.objects.with_details()
    permission_classes = [permissions.IsAuthenticatedOrReadOnly, IsOwnerOrStaff]
    serializer_class = ProductSerializer
    filterset_class = ProductFilter
    # Ordering comes last: it replaces the order by relevance only if the client asks for one.
    filter_backends = [
        DjangoFilterBackend,
        InStockFilterBackend,
        ProductSearchFilterBackend,
        OrderingFilter,
    ]
    ordering_fields = [r'name', r'price', r'stock', r'created']
    lookup_field = r'slug'

    def get_permissions(self):
        if self.action in [r'list_user_products']:
            self.permission_classes = [permissions.AllowAny]
        return super().get_permissions()

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ProductDetailSerializer
        return super().get_serializer_class()

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @extend_schema(
        operation_id='product_recommendations',
        description='Up to 10 products for this visitor, based on earlier orders, the wishlist and the cart.',
        tags=['Products'],
        filters=False,
        responses=ProductSerializer(many=True),
    )
    @action(detail=False, methods=['get'], pagination_class=None, permission_classes=[permissions.AllowAny])
    def recommendations(self, request):
        products = Recommender().suggest_for_user(request.user, cart_product_ids=Cart(request).cart)
        return Response(self.get_serializer(products, many=True).data)

    @action(detail=False, methods=[r'get'], url_path=r'user-products', url_name=r'user-products')
    def list_user_products(self, request):
        """Products of one seller, including those that are sold out."""
        username = request.query_params.get('username')
        if username:
            queryset = self.get_queryset().filter(user__username=username)
        elif request.user.is_authenticated:
            queryset = self.get_queryset().filter(user=request.user)
        else:
            return Response({"detail": "Authentication required to view your products."}, status=401)
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


@extend_schema_view(
    list=extend_schema(
        operation_id=r"category\_list",
        description=r"List all product categories. Publicly accessible.",
        tags=[r"Categories"],
        responses={
            200: OpenApiResponse(description=r"Categories retrieved successfully."),
        },
    ),
    retrieve=extend_schema(
        operation_id=r"category\_retrieve",
        description=r"Retrieve a single category by slug.",
        tags=[r"Categories"],
        responses={
            200: OpenApiResponse(description=r"Category details retrieved successfully."),
            404: OpenApiResponse(description=r"Category not found."),
        },
    ),
    create=extend_schema(
        operation_id=r"category\_create",
        description=r"Create a new category. Requires admin privileges.",
        tags=[r"Categories"],
        responses={
            201: OpenApiResponse(description=r"Category created successfully."),
            400: OpenApiResponse(description=r"Invalid input data."),
            401: OpenApiResponse(description=r"Authentication required."),
            403: OpenApiResponse(description=r"Admin privileges required."),
        },
    ),
    update=extend_schema(
        operation_id=r"category\_update",
        description=r"Update an existing category. Requires admin privileges.",
        tags=[r"Categories"],
        responses={
            200: OpenApiResponse(description=r"Category updated successfully."),
            400: OpenApiResponse(description=r"Invalid input data."),
            401: OpenApiResponse(description=r"Authentication required."),
            403: OpenApiResponse(description=r"Admin privileges required."),
            404: OpenApiResponse(description=r"Category not found."),
        },
    ),
    partial_update=extend_schema(
        operation_id=r"category\_partial\_update",
        description=r"Partially update an existing category. Requires admin privileges.",
        tags=[r"Categories"],
        responses={
            200: OpenApiResponse(description=r"Category updated successfully."),
            400: OpenApiResponse(description=r"Invalid input data."),
            401: OpenApiResponse(description=r"Authentication required."),
            403: OpenApiResponse(description=r"Admin privileges required."),
            404: OpenApiResponse(description=r"Category not found."),
        },
    ),
    destroy=extend_schema(
        operation_id=r"category\_destroy",
        description=r"Delete a category. Requires admin privileges.",
        tags=[r"Categories"],
        responses={
            204: OpenApiResponse(description=r"Category deleted successfully."),
            401: OpenApiResponse(description=r"Authentication required."),
            403: OpenApiResponse(description=r"Admin privileges required."),
            404: OpenApiResponse(description=r"Category not found."),
        },
    ),
)
class CategoryViewSet(PaginationMixin, viewsets.ModelViewSet):
    """
    API endpoint for managing product categories.
    Allows listing and retrieving categories for all users.
    Creation, update, and deletion require admin privileges.
    """

    queryset = Category.objects.prefetch_related('attributes').all()
    permission_classes = [permissions.AllowAny]
    serializer_class = CategorySerializer
    lookup_field = r'slug'

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            self.permission_classes = [permissions.AllowAny]
        else:
            self.permission_classes = [permissions.IsAdminUser]
        return super().get_permissions()


@extend_schema_view(
    list=extend_schema(description='The saved products of the current user, the newest first.', tags=['Wishlist']),
    create=extend_schema(description='Save a product. Saving it again changes nothing.', tags=['Wishlist']),
    destroy=extend_schema(description='Remove a product from the wishlist.', tags=['Wishlist']),
)
class WishlistViewSet(
    PaginationMixin, mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    queryset = WishlistItem.objects.none()
    serializer_class = WishlistItemSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = 'product'
    lookup_url_kwarg = 'product_id'
    lookup_value_converter = 'uuid'

    def get_queryset(self):
        return WishlistItem.objects.filter(user=self.request.user).prefetch_related(
            Prefetch('product', Product.objects.with_details())
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product = serializer.validated_data['product']
        _, created = WishlistItem.objects.get_or_create(user=request.user, product=product)
        item = self.get_queryset().get(product=product)
        return Response(
            self.get_serializer(item).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )
