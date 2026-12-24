from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView

from ecommerce_api.core.api_standard_response import ApiResponse
from orders.models import Order
from payment.models import Payment

from .providers import get_provider

CITIES_CACHE_TIMEOUT = 60 * 60 * 24


class CityListAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id='shipping_cities',
        description='The cities that the shipping provider delivers to, with their codes. Cached for a day.',
        tags=['Shipping'],
        responses={200: OpenApiResponse(description='The answer of the shipping provider.')},
    )
    def get(self, request):
        cache_key = f'shipping:{settings.SHIPPING_PROVIDER}:cities'
        cities = cache.get(cache_key)
        if cities is None:
            cities = get_provider().get_cities()
            if cities.get('error'):
                return ApiResponse.error(
                    message='Failed to get city list', status_code=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
            cache.set(cache_key, cities, CITIES_CACHE_TIMEOUT)
        return ApiResponse.success(data=cities)


class CalculateShippingCostAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='shipping_calculate_cost',
        description='Get a quote for an unpaid order of the current user, and use it as its shipping cost.',
        tags=['Shipping'],
        request=inline_serializer('ShippingCostRequest', {'order_id': serializers.UUIDField()}),
        responses={
            200: OpenApiResponse(description='The new shipping cost.'),
            400: OpenApiResponse(description='No order id, no address, or the order can no longer be changed.'),
            404: OpenApiResponse(description='The user has no such order.'),
        },
    )
    def post(self, request):
        order_id = request.data.get('order_id')
        if not order_id:
            return ApiResponse.error(message='Order ID is required', status_code=status.HTTP_400_BAD_REQUEST)
        order = self.get_order(order_id)
        error = self.get_error(order)
        if error:
            return ApiResponse.error(message=error, status_code=status.HTTP_400_BAD_REQUEST)

        response = get_provider().get_shipping_quote(order)
        try:
            # Assuming the first quote is the desired one
            quote = response['data'][0]['price']
            shipping_cost = Decimal(str(quote))
        except (KeyError, IndexError, TypeError, InvalidOperation):
            return ApiResponse.error(
                message='Failed to get shipping cost', status_code=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=order.pk)
            error = self.get_error(order)  # It may have been paid while we waited for the quote.
            if error:
                return ApiResponse.error(message=error, status_code=status.HTTP_400_BAD_REQUEST)
            order.shipping_cost = shipping_cost
            order.calculate_total_payable()
            order.save()
        return ApiResponse.success(data={'shipping_cost': quote})

    def get_order(self, order_id):
        orders = Order.objects.all() if self.request.user.is_staff else self.request.user.orders
        try:
            return orders.get(order_id=serializers.UUIDField().run_validation(order_id))
        except (Order.DoesNotExist, serializers.ValidationError) as error:
            raise Http404 from error

    @staticmethod
    def get_error(order):
        if not order.shipping_address:
            return 'Order address is not set'
        started = order.payments.exclude(status=Payment.Status.FAILED).exists()
        if order.status != Order.Status.PENDING or started:
            return 'The shipping cost can no longer be changed'
        return None
