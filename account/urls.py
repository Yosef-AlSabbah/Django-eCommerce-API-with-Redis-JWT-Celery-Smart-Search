from django.urls import path

# Import views for user management and authentication
from .views import (
    ActivateView,
    ConfirmPhoneView,
    RequestOTP,
    TokenDestroyView,
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
    UserViewSet,
    VerifyOTP,
)

# Application namespace to avoid conflicts
app_name = 'auth'

# Define actions for UserViewSet
user_create = UserViewSet.as_view({'post': 'create'}, throttle_scope='register')
user_activate = UserViewSet.as_view({'post': 'activation'}, throttle_scope='login')
user_set_password = UserViewSet.as_view({'post': 'set_password'}, throttle_scope='login')
user_reset_password = UserViewSet.as_view({'post': 'reset_password'}, throttle_scope='email')
user_reset_password_confirm = UserViewSet.as_view({'post': 'reset_password_confirm'}, throttle_scope='login')

urlpatterns = [
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ AUTHENTICATION URLS ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # User registration
    path('register/', user_create, name='register'),
    # User activation
    path('activate/', user_activate, name='activate'),
    path('activate/<str:uid>/<str:token>/', ActivateView.as_view(), name='activate-form'),
    # Set password
    path('set-password/', user_set_password, name='set_password'),
    # Reset password
    path('reset-password/', user_reset_password, name='reset_password'),
    # Confirm password reset
    path('reset-password-confirm/', user_reset_password_confirm, name='reset_password_confirm'),
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ USER Authentication URLS ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # Obtain a new JWT token
    path('token/create/', TokenObtainPairView.as_view(), name='jwt-create'),
    # Refresh an existing JWT token
    path('token/refresh/', TokenRefreshView.as_view(), name='jwt-refresh'),
    # Verify an existing JWT token
    path('token/verify/', TokenVerifyView.as_view(), name='jwt-verify'),
    # Destroy an existing JWT token
    path('token/destroy/', TokenDestroyView.as_view(), name='jwt-destroy'),
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ USER MANAGEMENT URLS ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # Current authenticated user endpoint with multiple HTTP methods
    path('me/', UserViewSet.as_view({'get': 'me', 'put': 'me', 'patch': 'me', 'delete': 'me'}), name='current_user'),
    path('staff-check/', UserViewSet.as_view({'get': 'staff_check'}), name='staff_check'),
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ OTP AUTHENTICATION URLS ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    path('request-otp/', RequestOTP.as_view(), name='request-otp'),
    path('confirm-phone/', ConfirmPhoneView.as_view(), name='confirm-phone'),
    path('verify-otp/', VerifyOTP.as_view(), name='verify-otp'),
]
