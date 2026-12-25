from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from ecommerce_api.core.api_standard_response import ApiResponse

from .services import CodeNotSent, OTPError, send_code, verify_code


class RequestOTPSerializer(serializers.Serializer):
    phone = serializers.CharField()


class VerifyOTPSerializer(RequestOTPSerializer):
    code = serializers.CharField()


class RequestOTP(APIView):
    """Send a one-time code to a phone number."""

    # No authentication, so that an expired token does not stop anyone from signing in again.
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = 'otp_request'

    @extend_schema(
        tags=['User Authentication'],
        request=RequestOTPSerializer,
        responses={
            200: OpenApiResponse(description='The code was sent.'),
            400: OpenApiResponse(description='The phone number is missing or invalid.'),
            429: OpenApiResponse(description='Too many codes were requested.'),
        },
    )
    def post(self, request):
        phone = request.data.get('phone')
        if not phone:
            return self.error('Phone number is required')
        try:
            send_code(phone)
        except CodeNotSent as error:
            return self.error(error.message, status.HTTP_500_INTERNAL_SERVER_ERROR)
        except OTPError as error:
            return self.error(error.message)
        return self.sent()

    def error(self, message, status_code=status.HTTP_400_BAD_REQUEST):
        return ApiResponse.error(message=message, status_code=status_code)

    def sent(self):
        return ApiResponse.success(message='OTP sent successfully')


class VerifyOTP(APIView):
    """Exchange a one-time code for a pair of tokens."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = 'otp_verify'

    @extend_schema(
        tags=['User Authentication'],
        request=VerifyOTPSerializer,
        responses={
            200: OpenApiResponse(description='Access and refresh token.'),
            400: OpenApiResponse(description='The code is wrong or expired.'),
        },
    )
    def post(self, request):
        phone = request.data.get('phone')
        code = request.data.get('code')
        if not phone or not code:
            return self.error('Phone and code are required')
        try:
            user = verify_code(phone, code)
        except OTPError as error:
            return self.error(self.describe(error))
        refresh = RefreshToken.for_user(user)
        return self.tokens({'refresh': str(refresh), 'access': str(refresh.access_token)})

    def describe(self, error):
        # This endpoint has always used one message for both cases.
        message = error.message
        return 'Invalid or expired OTP' if message in ('Invalid OTP', 'OTP has expired') else message

    def error(self, message):
        return ApiResponse.error(message=message, status_code=status.HTTP_400_BAD_REQUEST)

    def tokens(self, data):
        return ApiResponse.success(data=data, message='OTP verified successfully')
