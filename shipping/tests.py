from unittest.mock import Mock, patch

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from account.models import Address
from account.models import UserAccount as User
from orders.models import Order, OrderItem
from payment.models import Payment
from shop.models import Attribute, Category, Product, ProductAttribute

from .providers import PostexShippingProvider
from .tasks import create_postex_shipment_task


class ShippingAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='test@example.com', username='testuser', password='testpassword')
        self.address = Address.objects.create(
            user=self.user,
            receiver_name='Test Receiver',
            receiver_phone='1234567890',
            full_address='123 Test St',
            city_code='1',
            postal_code='12345',
        )
        self.order = Order.objects.create(user=self.user, address=self.address, total_payable=10000)
        self.client.force_authenticate(user=self.user)

    @patch('shipping.providers.PostexShippingProvider.get_cities')
    def test_get_city_list_success(self, mock_get_cities):
        mock_response = {'data': [{'id': 1, 'name': 'Tehran'}]}
        mock_get_cities.return_value = mock_response

        url = reverse('shipping:city-list')
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['data'], mock_response)
        mock_get_cities.assert_called_once()

    @patch('shipping.providers.PostexShippingProvider.get_cities')
    def test_get_city_list_failure(self, mock_get_cities):
        mock_get_cities.return_value = {'error': 'API Error'}

        url = reverse('shipping:city-list')
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertEqual(response.data['message'], 'Failed to get city list')
        mock_get_cities.assert_called_once()

    @patch('shipping.providers.PostexShippingProvider.get_shipping_quote')
    def test_calculate_shipping_cost_success(self, mock_get_shipping_quote):
        mock_response = {'data': [{'price': 5000}]}
        mock_get_shipping_quote.return_value = mock_response

        url = reverse('shipping:calculate-cost')
        data = {'order_id': self.order.order_id}
        response = self.client.post(url, data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['data'], {'shipping_cost': 5000})

        self.order.refresh_from_db()
        self.assertEqual(self.order.shipping_cost, 5000)
        mock_get_shipping_quote.assert_called_once_with(self.order)

    @patch('shipping.providers.PostexShippingProvider.get_shipping_quote')
    def test_calculate_shipping_cost_failure(self, mock_get_shipping_quote):
        mock_get_shipping_quote.return_value = {'error': 'API Error'}

        url = reverse('shipping:calculate-cost')
        data = {'order_id': self.order.order_id}
        response = self.client.post(url, data)

        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertEqual(response.data['message'], 'Failed to get shipping cost')
        mock_get_shipping_quote.assert_called_once_with(self.order)

    def test_calculate_shipping_cost_no_order_id(self):
        url = reverse('shipping:calculate-cost')
        response = self.client.post(url, {})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['message'], 'Order ID is required')

    def test_calculate_shipping_cost_no_address(self):
        order = Order.objects.create(user=self.user)

        url = reverse('shipping:calculate-cost')
        data = {'order_id': order.order_id}
        response = self.client.post(url, data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['message'], 'Order address is not set')

    @patch('shipping.providers.PostexShippingProvider.get_shipping_quote')
    def test_quote_updates_the_total(self, mock_get_shipping_quote):
        mock_get_shipping_quote.return_value = {'data': [{'price': 5000}]}
        self.client.post(reverse('shipping:calculate-cost'), {'order_id': self.order.order_id})
        self.order.refresh_from_db()
        self.assertEqual(self.order.total_payable, 5000)

    @patch('shipping.providers.PostexShippingProvider.get_shipping_quote')
    def test_only_the_owner_can_change_an_order(self, mock_get_shipping_quote):
        url = reverse('shipping:calculate-cost')
        stranger = User.objects.create_user(email='other@example.com', username='other', password='testpassword')
        self.client.force_authenticate(user=stranger)
        self.assertEqual(self.client.post(url, {'order_id': self.order.order_id}).status_code, 404)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.post(url, {'order_id': self.order.order_id}).status_code, 401)
        mock_get_shipping_quote.assert_not_called()

    @patch('shipping.providers.PostexShippingProvider.get_shipping_quote')
    def test_cost_is_fixed_once_a_payment_has_started(self, mock_get_shipping_quote):
        Payment.objects.create(order=self.order, gateway='zibal', track_id='1', amount=10000)
        response = self.client.post(reverse('shipping:calculate-cost'), {'order_id': self.order.order_id})
        self.assertEqual(response.status_code, 400)
        mock_get_shipping_quote.assert_not_called()

    def test_invalid_order_id(self):
        response = self.client.post(reverse('shipping:calculate-cost'), {'order_id': 'abc'})
        self.assertEqual(response.status_code, 404)


class ShipmentTests(APITestCase):
    def setUp(self):
        user = User.objects.create_user(email='test@example.com', username='testuser', password='testpassword')
        address = Address.objects.create(
            user=user,
            receiver_name='Receiver',
            receiver_phone='1234567890',
            full_address='123 Test St',
            city_code=7,
            postal_code='12345',
        )
        self.order = Order.objects.create(user=user, address=address, status=Order.Status.PAID, total_payable=300)
        category = Category.objects.create(name='Category')
        weight = Attribute.objects.get(name='Weight')  # Created by a migration
        for name, value in (('Kettle', 1200), ('Cup', '"250.0"'), ('Card', 'light'), ('Voucher', None)):
            product = Product.objects.create(name=name, category=category, price=10, stock=5, user=user)
            if value is not None:
                ProductAttribute.objects.create(product=product, attribute=weight, value=value)
            OrderItem.objects.create(order=self.order, product=product, quantity=2)

    @patch('shipping.providers.requests.request')
    def test_shipment_is_created_once(self, request):
        request.return_value = Mock(json=lambda: {'data': [{'id': 9, 'tracking_code': 'ABC'}]})
        with self.settings(DEFAULT_PRODUCT_WEIGHT=5):
            create_postex_shipment_task(self.order.pk)
            create_postex_shipment_task(self.order.pk)
        request.assert_called_once()
        parcel = request.call_args.kwargs['json']['parcels'][0]
        self.assertEqual(parcel['parcel_properties'], {'total_weight': 2 * (1200 + 250 + 5 + 5), 'total_value': 300})
        self.assertEqual(parcel['to']['location']['city_code'], 7)
        self.assertEqual(parcel['parcel_items'][0], {'name': 'Kettle', 'count': 2})
        self.assertIsNotNone(request.call_args.kwargs['timeout'])

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PROCESSING)
        self.assertEqual(self.order.shipping_tracking_code, 'ABC')
        self.assertEqual(self.order.postex_shipment_id, '9')

    @patch('shipping.providers.requests.request')
    def test_unpaid_orders_are_not_shipped(self, request):
        Order.objects.update(status=Order.Status.PENDING)
        create_postex_shipment_task(self.order.pk)
        request.assert_not_called()

    @patch('shipping.providers.requests.request')
    def test_nothing_is_sent_without_a_key(self, request):
        with self.settings(POSTEX_API_KEY=''):
            self.assertIn('error', PostexShippingProvider().get_cities())
        request.assert_not_called()
