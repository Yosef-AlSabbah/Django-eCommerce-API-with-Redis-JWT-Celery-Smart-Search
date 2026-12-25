from django.conf import settings
from django.test import Client, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from orders.models import Order
from orders.tests.test_orders import create_shop, order

DUMMIES = {
    'CACHES': {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'dummy'}},
    'PAYMENT_GATEWAY': 'dummy',
    'PAYMENT_GATEWAYS': {**settings.PAYMENT_GATEWAYS, 'dummy': 'payment.gateways.DummyGateway'},
    'SHIPPING_PROVIDER': 'dummy',
    'SHIPPING_PROVIDERS': {'dummy': 'shipping.providers.DummyShippingProvider'},
}


@override_settings(**DUMMIES)
class CompleteOrderTest(APITestCase):
    """From the cart to the shipment, without any outside service."""

    def setUp(self):
        create_shop(self)
        self.client.force_authenticate(self.user)
        response = order(self.client, self.product, self.address, quantity=2)
        self.order_id = response.data['order_id']

    def pay(self, result):
        response = self.client.post(reverse('payment:process', args=[self.order_id]))
        page = response.data['data']['payment_url']
        self.assertTrue(page.startswith('http://testserver/payment/dummy/'))
        browser = Client()
        self.assertContains(browser.get(page), self.order_id)
        with self.captureOnCommitCallbacks(execute=True):
            return browser.post(page, {'result': result}, follow=True)

    def test_everything_goes_well(self):
        response = self.client.post(reverse('shipping:calculate-cost'), {'order_id': self.order_id})
        self.assertEqual(response.data['data'], {'shipping_cost': 14})
        self.assertEqual(self.pay('paid').status_code, 200)
        placed = Order.objects.get()
        self.assertEqual((placed.status, placed.payment_status), ('processing', 'success'))
        self.assertEqual((placed.payment_gateway, placed.shipping_provider), ('dummy', 'dummy'))
        self.assertTrue(placed.shipping_tracking_code.startswith('DUMMY'))
        self.assertEqual([change.status for change in placed.history.all()], ['pending', 'paid', 'processing'])

    def test_a_declined_payment_can_be_repeated(self):
        self.assertEqual(self.pay('declined').status_code, 400)
        self.assertEqual(Order.objects.get().status, 'pending')
        self.assertEqual(self.pay('paid').status_code, 200)

    def test_the_page_exists_only_with_the_dummy_gateway(self):
        page = self.client.post(reverse('payment:process', args=[self.order_id])).data['data']['payment_url']
        with self.settings(PAYMENT_GATEWAYS=settings.PAYMENT_GATEWAYS | {}, PAYMENT_GATEWAY='zibal'):
            del settings.PAYMENT_GATEWAYS['dummy']
            self.assertEqual(self.client.get(page).status_code, 404)
        self.assertEqual(self.client.get(reverse('payment:dummy', args=['unknown'])).status_code, 404)
