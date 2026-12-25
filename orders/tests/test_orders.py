from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from account.models import Address
from coupons.models import Coupon
from orders.models import Order, OrderItem
from shop.models import Category, Product

User = get_user_model()


def create_shop(test, stock=10):
    test.user = User.objects.create_user(username='buyer', email='buyer@example.com', password='password')
    test.other = User.objects.create_user(username='other', email='other@example.com', password='password')
    test.seller = User.objects.create_user(username='seller', email='seller@example.com', password='password')
    test.staff = User.objects.create_user(
        username='staff', email='staff@example.com', password='password', is_staff=True
    )
    test.category = Category.objects.create(name='Category')
    test.product = Product.objects.create(
        name='Lamp', category=test.category, price=Decimal('100.00'), stock=stock, user=test.seller
    )
    test.address = create_address(test.user)


def create_address(user):
    return Address.objects.create(
        user=user,
        province='Gaza',
        city='Gaza',
        postal_code='970',
        full_address='1 Sea Street',
        receiver_name='Receiver',
        receiver_phone='0599000000',
    )


def create_coupon(**kwargs):
    now = timezone.now()
    return Coupon.objects.create(
        **{
            'code': 'TEN',
            'discount': 10,
            'max_usage': 5,
            'valid_from': now - timedelta(days=1),
            'valid_to': now + timedelta(days=1),
            **kwargs,
        }
    )


def order(client, product, address, quantity=1, **data):
    """Put a product in the cart and order it."""
    url = reverse('api-v1:cart-add', kwargs={'product_id': product.pk})
    response = client.post(url, {'quantity': quantity, 'override': True})
    assert response.status_code == 200, response.data
    return client.post(reverse('api-v1:order-list'), {'address_id': address.pk, **data})


class CreateOrderTest(APITestCase):
    def setUp(self):
        create_shop(self)
        self.client.force_authenticate(self.user)

    def test_order_remembers_what_was_bought(self):
        response = order(self.client, self.product, self.address, quantity=2)
        self.assertEqual(response.status_code, 201)
        url = reverse('api-v1:order-detail', kwargs={'pk': response.data['order_id']})
        address = response.data['address']
        self.assertEqual(address, '1 Sea Street, Gaza, Gaza')

        self.product.price = Decimal('500.00')
        self.product.name = 'Changed'
        self.product.save()
        self.address.delete()
        item = self.client.get(url).data['items'][0]
        self.assertEqual((item['product_name'], item['unit_price'], item['price']), ('Lamp', '100.00', '200.00'))
        self.assertEqual(self.client.get(url).data['address'], address)

        self.product.delete()
        response = self.client.get(url)
        self.assertEqual(response.data['items'][0]['product'], 'Lamp')
        self.assertEqual(response.data['total_payable'], '233.00')

    @override_settings(TAX_RATE=Decimal('0.2'), SHIPPING_FLAT_RATE=Decimal('0'))
    def test_tax_and_shipping_come_from_the_settings(self):
        response = order(self.client, self.product, self.address)
        self.assertEqual(response.data['tax_amount'], '20.00')
        self.assertEqual(response.data['total_payable'], '120.00')

    def test_not_enough_stock(self):
        response = order(self.client, self.product, self.address, quantity=11)
        self.assertEqual(response.status_code, 400)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 10)
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(self.client.session['cart'][str(self.product.pk)]['quantity'], 11)

    def test_empty_cart_and_foreign_address(self):
        url = reverse('api-v1:order-list')
        self.assertEqual(self.client.post(url, {'address_id': self.address.pk}).status_code, 400)
        response = order(self.client, self.product, create_address(self.other))
        self.assertEqual(response.status_code, 400)
        self.assertIn('address_id', response.data['errors'])

    def test_coupon_limits(self):
        coupon = create_coupon(max_usage=1, min_purchase_amount=150)
        response = order(self.client, self.product, self.address, coupon_code='ten')
        self.assertIn('minimum purchase', response.data['errors']['coupon_code'][0])
        response = order(self.client, self.product, self.address, quantity=2, coupon_code='ten')
        self.assertEqual(response.data['discount_amount'], '20.00')
        coupon.refresh_from_db()
        self.assertEqual(coupon.usage_count, 1)
        response = order(self.client, self.product, self.address, quantity=2, coupon_code='ten')
        self.assertIn('usage limit', response.data['errors']['coupon_code'][0])

    def test_coupon_of_the_cart_can_be_removed(self):
        coupon = create_coupon()
        url = reverse('api-v1:coupon-apply-coupon')
        self.assertEqual(self.client.post(url, {'code': 'TEN'}).status_code, 200)
        Coupon.objects.filter(pk=coupon.pk).update(valid_to=timezone.now() - timedelta(hours=1))
        self.assertEqual(order(self.client, self.product, self.address).status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(order(self.client, self.product, self.address).status_code, 201)

    def test_order_survives_a_broken_queue(self):
        with patch('orders.tasks.send_order_confirmation_email.delay', side_effect=ConnectionError):
            with self.captureOnCommitCallbacks(execute=True):
                response = order(self.client, self.product, self.address)
        self.assertEqual(response.status_code, 201)


class OrderAccessTest(APITestCase):
    def setUp(self):
        create_shop(self)
        self.order = Order.objects.create(user=self.user, address=self.address)
        OrderItem.objects.create(order=self.order, product=self.product)
        self.url = reverse('api-v1:order-detail', kwargs={'pk': self.order.pk})

    def test_customers_see_only_their_orders(self):
        for user, expected in ((self.user, 200), (self.staff, 200), (self.other, 404), (self.seller, 404)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(self.url).status_code, expected, user)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_only_staff_can_change_orders(self):
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.patch(self.url, {'status': 'paid'}).status_code, 403)
        self.client.force_authenticate(self.staff)
        for value in ('shipped', 'Shipped'):
            response = self.client.patch(self.url, {'status': value, 'shipping_tracking_code': 'T1'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data['status'], 'Shipped')
        self.order.refresh_from_db()
        self.assertEqual((self.order.status, self.order.shipping_tracking_code), ('shipped', 'T1'))
        self.assertEqual(self.client.patch(self.url, {'status': 'lost'}).status_code, 400)

    def test_changing_the_shipping_cost_updates_the_total(self):
        self.client.force_authenticate(self.staff)
        response = self.client.patch(self.url, {'shipping_cost': '7.50'})
        self.assertEqual(response.data['total_payable'], '107.50')


class AddressTest(APITestCase):
    def setUp(self):
        create_shop(self)
        self.url = reverse('api-v1:address-list')
        self.data = {
            'province': 'Gaza',
            'city': 'Rafah',
            'postal_code': '971',
            'full_address': '2 Sea Street',
            'receiver_name': 'Someone',
            'receiver_phone': '0599111111',
        }

    def test_users_manage_only_their_own_addresses(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.client.force_authenticate(self.other)
        response = self.client.post(self.url, self.data)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Address.objects.get(pk=response.data['id']).user, self.other)
        self.assertEqual([item['city'] for item in self.client.get(self.url).data['data']], ['Rafah'])
        foreign = reverse('api-v1:address-detail', kwargs={'pk': self.address.pk})
        for method in (self.client.get, self.client.delete, self.client.patch):
            self.assertEqual(method(foreign).status_code, 404)


class CouponAdministrationTest(APITestCase):
    def test_partial_update(self):
        create_shop(self)
        coupon = create_coupon()
        url = reverse('api-v1:coupon-detail', kwargs={'pk': coupon.pk})
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.patch(url, {'discount': 15}).data['discount'], 15)
        self.assertEqual(self.client.patch(url, {'discount': 0}).status_code, 400)
        self.assertEqual(self.client.patch(url, {'valid_to': coupon.valid_from}).status_code, 400)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.patch(url, {'discount': 15}).status_code, 403)


def run_together(function, arguments):
    """Call the function with every argument at the same time, and return the results."""

    def run(argument):
        try:
            return function(argument)
        finally:
            connection.close()

    with ThreadPoolExecutor(len(arguments)) as pool:
        return list(pool.map(run, arguments))


@skipUnlessDBFeature('has_select_for_update')
class ConcurrentCheckoutTest(TransactionTestCase):
    def test_the_last_unit_is_sold_once(self):
        create_shop(self, stock=1)
        coupon = create_coupon(max_usage=1)
        clients = []
        for number in range(4):
            user = User.objects.create_user(username=f'user{number}', email=f'{number}@example.com')
            client = APIClient()
            client.force_authenticate(user)
            url = reverse('api-v1:cart-add', kwargs={'product_id': self.product.pk})
            client.post(url, {'quantity': 1})
            clients.append((client, create_address(user)))

        statuses = run_together(
            lambda item: (
                item[0].post(reverse('api-v1:order-list'), {'address_id': item[1].pk, 'coupon_code': 'TEN'}).status_code
            ),
            clients,
        )
        self.assertEqual(sorted(statuses), [201, 400, 400, 400])
        self.product.refresh_from_db()
        coupon.refresh_from_db()
        self.assertEqual((self.product.stock, coupon.usage_count), (0, 1))

    @patch('payment.gateways.ZibalGateway.verify_payment', return_value={'result': 100, 'amount': 1000})
    @patch('shipping.tasks.create_postex_shipment_task.delay')
    def test_simultaneous_confirmations_of_a_payment(self, create_shipment, verify_payment):
        from payment.models import Payment

        create_shop(self)
        unreserved = Order.objects.create(user=self.user, total_payable=100)
        OrderItem.objects.create(order=unreserved, product=self.product)
        Payment.objects.create(order=unreserved, gateway='zibal', track_id='1', amount=100)
        statuses = run_together(
            lambda _: APIClient().get(reverse('payment:verify'), {'trackId': '1'}).status_code, range(4)
        )
        self.assertEqual(statuses, [200] * 4)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 9)
        create_shipment.assert_called_once()
