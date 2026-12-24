from django.shortcuts import get_object_or_404
from django.urls import reverse
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView

from ecommerce_api.core.api_standard_response import ApiResponse
from orders.models import Order

from .services import PaymentError, confirm_payment, start_payment


@extend_schema_view(
    post=extend_schema(
        operation_id="payment_process",
        description="Create a Zibal payment request for an order of the current user.",
        tags=["Payments"],
        responses={
            201: OpenApiResponse(description="Zibal payment URL created successfully."),
            400: OpenApiResponse(description="Already paid, canceled or out of stock, or the gateway refused."),
        },
    )
)
class PaymentProcessAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, order_id):
        order = get_object_or_404(Order, order_id=order_id, user=request.user)
        callback_url = request.build_absolute_uri(reverse("payment:verify"))
        try:
            payment_url = start_payment(order, callback_url)
        except PaymentError as error:
            return ApiResponse.error(message=error.message, status_code=error.status_code)
        return ApiResponse.success(data={"payment_url": payment_url}, status_code=status.HTTP_201_CREATED)


@extend_schema_view(
    get=extend_schema(
        operation_id="payment_verify",
        description="Verify a Zibal payment.",
        tags=["Payments"],
        responses={
            200: OpenApiResponse(description="Payment verified successfully."),
            400: OpenApiResponse(description="The payment was not made, or it needs a review."),
            404: OpenApiResponse(description="Unknown trackId."),
            503: OpenApiResponse(description="The gateway could not be reached. Try again."),
        },
    )
)
class PaymentVerifyAPIView(APIView):
    # The gateway redirects the browser of the customer here, without a token.
    permission_classes = [AllowAny]

    def get(self, request):
        track_id = request.query_params.get('trackId')
        if not track_id:
            return ApiResponse.error(message="trackId is required.", status_code=status.HTTP_400_BAD_REQUEST)
        try:
            confirm_payment(track_id)
        except PaymentError as error:
            return ApiResponse.error(message=error.message, status_code=error.status_code)
        return ApiResponse.success(message="Payment verified. Shipment creation is in progress.")
