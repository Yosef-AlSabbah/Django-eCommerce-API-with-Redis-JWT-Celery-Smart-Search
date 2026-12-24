from django.urls import include, path
from rest_framework.routers import SimpleRouter

from account.views import AddressViewSet

app_name = 'api-v1'

router = SimpleRouter()
router.register('addresses', AddressViewSet, basename='address')

urlpatterns = [
    path('', include(router.urls)),
    path('', include('shop.urls')),
    path('', include('orders.urls')),
    path('', include('cart.urls')),
    path('', include('coupons.urls')),
    path('chat/', include('chat.urls')),
]
