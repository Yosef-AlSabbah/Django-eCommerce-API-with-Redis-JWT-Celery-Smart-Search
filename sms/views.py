from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .providers import SmsIrProvider
from .models import OTPCode
import secrets
from django.utils import timezone
from datetime import timedelta
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import RefreshToken
from ecommerce_api.core.api_standard_response import ApiResponse

User = get_user_model()


class RequestOTP(APIView):
    def post(self, request):
        phone = request.data.get('phone')
        if not phone:
            return ApiResponse.error(message='Phone number is required', status_code=status.HTTP_400_BAD_REQUEST)

        code = str(secrets.randbelow(900000) + 100000)
        expires_at = timezone.now() + timedelta(minutes=5)
        OTPCode.objects.create(phone=phone, code=code, expires_at=expires_at)

        provider = SmsIrProvider()
        # You should get the template ID from settings
        from django.conf import settings
        template_id = settings.SMS_IR_OTP_TEMPLATE_ID
        response = provider.send_otp(phone, code, template_id)

        if response.get('error'):
            return ApiResponse.error(message='Failed to send OTP', status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return ApiResponse.success(message='OTP sent successfully', status_code=status.HTTP_200_OK)


class VerifyOTP(APIView):
    def post(self, request):
        phone = request.data.get('phone')
        code = request.data.get('code')
        if not phone or not code:
            return ApiResponse.error(message='Phone and code are required', status_code=status.HTTP_400_BAD_REQUEST)

        try:
            otp = OTPCode.objects.get(phone=phone, code=code, used=False, expires_at__gte=timezone.now())
        except OTPCode.DoesNotExist:
            return ApiResponse.error(message='Invalid or expired OTP', status_code=status.HTTP_400_BAD_REQUEST)

        otp.used = True
        otp.save()

        user, created = User.objects.get_or_create(phone_number=phone)
        if created:
            # You might want to set a dummy email or handle user creation more gracefully
            user.email = f'{phone}@example.com'
            user.set_unusable_password()
            user.save()

        refresh = RefreshToken.for_user(user)
        data = {
            'refresh': str(refresh),
            'access': str(refresh.access_token),
        }
        return ApiResponse.success(data=data, message='OTP verified successfully')
