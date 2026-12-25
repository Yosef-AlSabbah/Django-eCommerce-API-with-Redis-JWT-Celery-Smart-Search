from django.shortcuts import render
from django.views import View
from djoser.views import UserViewSet as BaseUserViewSet
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenBlacklistView
from rest_framework_simplejwt.views import TokenObtainPairView as BaseTokenObtainPairView
from rest_framework_simplejwt.views import TokenRefreshView as BaseTokenRefreshView
from rest_framework_simplejwt.views import TokenVerifyView as BaseTokenVerifyView

from ecommerce_api.core.api_standard_response import ApiResponse
from sms import views as sms_views
from sms.services import OTPError, confirm_phone

from .models import Address, Profile
from .serializers import AddressSerializer, RefreshTokenSerializer, UserProfileSerializer


class UserViewSet(BaseUserViewSet):
    """
    View for managing user actions including profile operations and authentication flows.
    """

    # Set per route in urls.py. Sending e-mails and guessing passwords have their own limits.
    throttle_scope = None

    @extend_schema(
        operation_id="user_me_retrieve",
        description="Retrieve the authenticated user's profile.",
        tags=["User Management"],
        methods=['GET'],
        responses={
            200: UserProfileSerializer,
            400: OpenApiResponse(description="Invalid request."),
        },
    )
    @extend_schema(
        operation_id="user_me_update",
        description="Update the authenticated user's profile.",
        tags=["User Management"],
        methods=['PUT'],
        responses={
            200: UserProfileSerializer,
            400: OpenApiResponse(description="Invalid request."),
        },
    )
    @extend_schema(
        operation_id="user_me_partial_update",
        description="Partially update the authenticated user's profile.",
        tags=["User Management"],
        methods=['PATCH'],
        responses={
            200: UserProfileSerializer,
            400: OpenApiResponse(description="Invalid request."),
        },
    )
    @extend_schema(
        operation_id="user_me_delete",
        description="Delete the authenticated user's profile.",
        tags=["User Management"],
        methods=['DELETE'],
        responses={
            204: OpenApiResponse(description="No Content"),
            400: OpenApiResponse(description="Invalid request."),
        },
    )
    @action(detail=False, methods=['get', 'put', 'patch', 'delete'])
    def me(self, request, *args, **kwargs):
        """
        Manage operations on the authenticated user's profile.
        """
        # Get the user's profile for serialization
        profile, created = Profile.objects.get_or_create(user=request.user)

        if request.method == "GET":
            serializer = UserProfileSerializer(profile, context={'request': request})
            return Response({"message": "Profile retrieved", "data": serializer.data}, status=status.HTTP_200_OK)

        elif request.method in ["PUT", "PATCH"]:
            partial = request.method == "PATCH"
            serializer = UserProfileSerializer(
                profile, data=request.data, partial=partial, context={'request': request}
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()  # This calls the update method on the serializer
            return Response({"message": "Profile updated", "data": serializer.data}, status=status.HTTP_200_OK)

        elif request.method == "DELETE":
            user = request.user
            user.delete()
            return Response({"message": "Profile deleted"}, status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        operation_id="user_register",
        description="Register a new user account.",
        tags=["User Authentication"],
        methods=['POST'],
        responses={
            201: OpenApiResponse(
                description="User successfully registered. Please check your email to activate your account."
            ),
            400: OpenApiResponse(description="Invalid request."),
            500: OpenApiResponse(description="An internal error occurred."),
        },
    )
    def create(self, request, *args, **kwargs):
        """
        Handle POST requests to create a new user account.
        """
        response = super().create(request, *args, **kwargs)
        return Response(
            {
                "message": "User successfully registered. Please check your email to activate your account.",
                "data": response.data,
            },
            status=response.status_code,
        )

    @extend_schema(
        operation_id="user_activate",
        description="Activate a user account using the activation key.",
        tags=["User Authentication"],
        methods=['POST'],
        responses={
            200: OpenApiResponse(description="Account successfully activated."),
            400: OpenApiResponse(description="Invalid activation key."),
        },
    )
    def activation(self, request, *args, **kwargs):
        """
        Activate a user account using the activation key.
        """
        response = super().activation(request, *args, **kwargs)
        return Response(
            {"message": "Account successfully activated", "data": response.data}, status=response.status_code
        )

    @extend_schema(
        operation_id="user_set_password",
        description="Set a new password for the authenticated user.",
        tags=["User Management"],
        methods=['POST'],
        responses={
            200: OpenApiResponse(description="Password successfully updated."),
            400: OpenApiResponse(description="Invalid password input."),
        },
    )
    def set_password(self, request, *args, **kwargs):
        """
        Set a new password for the authenticated user.
        """
        response = super().set_password(request, *args, **kwargs)
        return Response(
            {"message": "Password successfully updated", "data": response.data}, status=response.status_code
        )

    @extend_schema(
        operation_id="user_reset_password",
        description="Initiate a password reset request.",
        tags=["User Management"],
        methods=['POST'],
        responses={
            200: OpenApiResponse(description="Password reset email sent."),
            400: OpenApiResponse(description="Invalid email address."),
        },
    )
    def reset_password(self, request, *args, **kwargs):
        """
        Initiate a password reset request.
        """
        response = super().reset_password(request, *args, **kwargs)
        return Response({"message": "Password reset email sent", "data": response.data}, status=response.status_code)

    @extend_schema(
        operation_id="user_reset_password_confirm",
        description="Confirm a password reset using the token and new password.",
        tags=["User Management"],
        methods=['POST'],
        responses={
            200: OpenApiResponse(description="Password successfully reset."),
            400: OpenApiResponse(description="Invalid token or password."),
        },
    )
    def reset_password_confirm(self, request, *args, **kwargs):
        """
        Confirm a password reset using the token and new password.
        """
        response = super().reset_password_confirm(request, *args, **kwargs)
        return Response({"message": "Password successfully reset", "data": response.data}, status=response.status_code)

    @extend_schema(
        operation_id="user_staff_check",
        description="Check if the authenticated user has staff privileges.",
        tags=["User Management"],
        responses={
            200: OpenApiResponse(description="Staff status retrieved successfully."),
            401: OpenApiResponse(description="Authentication required."),
        },
    )
    @action(detail=False, methods=['get'])
    def staff_check(self, request):
        """
        Check if the authenticated user is a staff member.
        """
        is_staff = request.user.is_staff
        return Response(
            {"is_staff": is_staff, "message": f"User {'is' if is_staff else 'is not'} a staff member"},
            status=status.HTTP_200_OK,
        )


class TokenObtainPairView(BaseTokenObtainPairView):
    """
    Handle POST requests to obtain a new pair of access and refresh tokens.
    """

    throttle_scope = 'login'

    @extend_schema(
        operation_id="token_obtain",
        description="Obtain a new pair of access and refresh tokens.",
        tags=["User Authentication"],
        responses={
            200: OpenApiResponse(description="Token successfully obtained."),
            400: OpenApiResponse(description="Invalid credentials."),
        },
    )
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        return Response({"message": "Token successfully obtained", "data": response.data}, status=response.status_code)


class TokenRefreshView(BaseTokenRefreshView):
    """
    Handle POST requests to refresh an access token using a refresh token.
    """

    @extend_schema(
        operation_id="token_refresh",
        description="Refresh an access token using a refresh token.",
        tags=["User Authentication"],
        responses={
            200: OpenApiResponse(description="Access token successfully refreshed."),
            400: OpenApiResponse(description="Invalid refresh token."),
        },
    )
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        return Response(
            {"message": "Access token successfully refreshed", "data": response.data}, status=response.status_code
        )


class TokenVerifyView(BaseTokenVerifyView):
    """
    Verify if an access token is valid.
    """

    @extend_schema(
        operation_id="token_verify",
        description="Verify if an access token is valid.",
        tags=["User Authentication"],
        responses={
            200: OpenApiResponse(description="Token is valid."),
            401: OpenApiResponse(description="Token is invalid or expired."),
        },
    )
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        return Response({"message": "Token is valid", "data": response.data}, status=response.status_code)


class TokenDestroyView(TokenBlacklistView):
    """
    Log out the user by blacklisting their refresh token.
    """

    serializer_class = RefreshTokenSerializer

    @extend_schema(
        operation_id="logout_user",
        description="Log out the user by blacklisting their refresh token.",
        tags=["User Authentication"],
        request=RefreshTokenSerializer,
        responses={
            205: OpenApiResponse(description="Successfully logged out"),
            400: OpenApiResponse(description="Invalid Token"),
        },
    )
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        refresh_token = serializer.validated_data["refresh"]
        token = RefreshToken(refresh_token)
        token.blacklist()
        return Response({"message": "Successfully logged out"}, status=status.HTTP_205_RESET_CONTENT)


@extend_schema(tags=["Addresses"])
class AddressViewSet(viewsets.ModelViewSet):
    """
    The delivery addresses of the current user. An order needs the id of one of them.
    Orders keep a copy, so editing or deleting an address does not change earlier orders.
    """

    serializer_class = AddressSerializer
    permission_classes = [IsAuthenticated]
    queryset = Address.objects.none()

    def get_queryset(self):
        return Address.objects.filter(user=self.request.user).order_by('id')

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class ActivateView(View):
    def get(self, request, uid, token):
        return render(
            request,
            'account/activate.html',
            {
                'uid': uid,
                'token': token,
            },
        )


class ConfirmPhoneView(APIView):
    """Add a phone number to the current account, with a code from `/auth/request-otp/`."""

    permission_classes = [IsAuthenticated]
    throttle_scope = 'otp_verify'

    @extend_schema(
        tags=['User Management'],
        request=sms_views.VerifyOTPSerializer,
        responses={
            200: OpenApiResponse(description='The number is confirmed and can be used to sign in.'),
            400: OpenApiResponse(description='The code is wrong, or another account uses the number.'),
        },
    )
    def post(self, request):
        serializer = sms_views.VerifyOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            confirm_phone(request.user, **serializer.validated_data)
        except OTPError as error:
            return ApiResponse.error(message=error.message, status_code=status.HTTP_400_BAD_REQUEST)
        return ApiResponse.success(message='The phone number is confirmed.')


class RequestOTP(sms_views.RequestOTP):
    """The same as `/sms/request-otp/`. The response has a shorter format."""

    def error(self, message, status_code=status.HTTP_400_BAD_REQUEST):
        return Response({'error': message}, status=status_code)

    def sent(self):
        return Response({'message': 'OTP sent successfully'})


class VerifyOTP(sms_views.VerifyOTP):
    """The same as `/sms/verify-otp/`. The response has a shorter format."""

    def describe(self, error):
        return error.message

    def error(self, message):
        return Response({'error': message}, status=status.HTTP_400_BAD_REQUEST)

    def tokens(self, data):
        return Response(data)
