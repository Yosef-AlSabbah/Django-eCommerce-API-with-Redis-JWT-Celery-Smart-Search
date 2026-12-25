from django.urls import path

from payment.views import DummyPaymentView, PaymentProcessAPIView, PaymentVerifyAPIView

app_name = 'payment'

urlpatterns = [
    path('process/<uuid:order_id>/', PaymentProcessAPIView.as_view(), name='process'),
    path('dummy/<str:track_id>/', DummyPaymentView.as_view(), name='dummy'),
    path('verify/', PaymentVerifyAPIView.as_view(), name='verify'),
]
