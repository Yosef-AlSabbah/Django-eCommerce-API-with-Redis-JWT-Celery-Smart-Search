from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from orders.models import Order, OrderItem
from shop.models import Category, Product

from .gateways import ZibalGateway
from .models import Payment

User = get_user_model()


class PaymentViewsTest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testuser', email='test@example.com', password='testpassword')
        self.category = Category.objects.create(name='Test Category')
        self.product = Product.objects.create(
            name='Test Product',
            category=self.category,
            user=self.user,
            stock=10,
            price=100,
        )
        self.order = Order.objects.create(user=self.user, total_payable=100)
        self.order_item = OrderItem.objects.create(order=self.order, product=self.product, quantity=1)
        self.client.force_authenticate(user=self.user)

    def start_payment(self, track_id='12345'):
        return Payment.objects.create(order=self.order, gateway='zibal', track_id=track_id, amount=100)

    def verify(self, track_id='12345'):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.get(reverse('payment:verify'), {'trackId': track_id})

    @patch('payment.gateways.ZibalGateway.create_payment_request')
    def test_successful_payment_request(self, mock_create_payment_request):
        mock_create_payment_request.return_value = {'result': 100, 'trackId': '12345'}
        url = reverse('payment:process', kwargs={'order_id': self.order.order_id})
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('payment_url', response.data['data'])
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_track_id, '12345')

    def test_already_paid_order(self):
        self.order.payment_status = Order.PaymentStatus.SUCCESS
        self.order.save()
        url = reverse('payment:process', kwargs={'order_id': self.order.order_id})
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['message'], 'This order has already been paid.')

    def test_insufficient_stock(self):
        self.product.stock = 0
        self.product.save()
        url = reverse('payment:process', kwargs={'order_id': self.order.order_id})
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Insufficient stock', response.data['message'])

    @patch('payment.gateways.ZibalGateway.create_payment_request')
    def test_gateway_failure(self, mock_create_payment_request):
        mock_create_payment_request.return_value = {'result': 101}
        url = reverse('payment:process', kwargs={'order_id': self.order.order_id})
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['message'], 'Failed to create payment request.')

    @patch('payment.gateways.ZibalGateway.verify_payment')
    @patch('shipping.tasks.create_postex_shipment_task.delay')
    def test_successful_payment_verification(self, mock_create_shipment, mock_verify_payment):
        self.start_payment()
        mock_verify_payment.return_value = {'result': 100, 'refNumber': '54321'}
        response = self.verify()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.SUCCESS)
        self.assertEqual(self.order.payment_ref_id, '54321')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 9)
        self.assertEqual(self.order.status, Order.Status.PAID)
        mock_create_shipment.assert_called_once_with(self.order.order_id)

    def test_invalid_track_id(self):
        url = reverse('payment:verify') + '?trackId=invalid'
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    @patch('payment.gateways.ZibalGateway.verify_payment')
    def test_gateway_verification_failure(self, mock_verify_payment):
        self.start_payment()
        mock_verify_payment.return_value = {'result': 101}
        response = self.verify()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.FAILED)

    @patch('payment.gateways.ZibalGateway.verify_payment')
    def test_insufficient_stock_after_payment(self, mock_verify_payment):
        self.start_payment()
        mock_verify_payment.return_value = {'result': 100}
        self.product.stock = 0
        self.product.save()
        response = self.verify()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.FAILED)
        self.assertEqual(Payment.objects.get().status, Payment.Status.REVIEW)

    @patch('payment.gateways.ZibalGateway.verify_payment')
    @patch('shipping.tasks.create_postex_shipment_task.delay')
    def test_repeated_verification_has_no_effect(self, mock_create_shipment, mock_verify_payment):
        self.start_payment()
        mock_verify_payment.return_value = {'result': 100, 'refNumber': '54321'}
        self.assertEqual(self.verify().status_code, 200)
        mock_verify_payment.return_value = {'result': 201}
        self.assertEqual(self.verify().status_code, 200)
        mock_verify_payment.return_value = {'result': 202}
        self.assertEqual(self.verify().status_code, 200)

        self.product.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.product.stock, 9)
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.SUCCESS)
        self.assertEqual(self.order.payment_ref_id, '54321')
        mock_create_shipment.assert_called_once()

    @patch('payment.gateways.ZibalGateway.verify_payment')
    @patch('shipping.tasks.create_postex_shipment_task.delay')
    def test_stock_taken_by_the_order_is_not_taken_again(self, mock_create_shipment, mock_verify_payment):
        Order.objects.update(stock_reserved=True)
        self.product.stock = 0  # The order took the last ones.
        self.product.save()
        self.start_payment()
        mock_verify_payment.return_value = {'result': 100}
        self.assertEqual(self.verify().status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 0)

    @patch('payment.gateways.ZibalGateway.verify_payment')
    def test_unreachable_gateway_changes_nothing(self, mock_verify_payment):
        self.start_payment()
        mock_verify_payment.return_value = {'error': 'timeout'}
        self.assertEqual(self.verify().status_code, 503)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.PENDING)
        self.assertEqual(Payment.objects.get().status, Payment.Status.PENDING)

    @patch('payment.gateways.ZibalGateway.verify_payment')
    @patch('shipping.tasks.create_postex_shipment_task.delay')
    def test_payments_that_do_not_fit_the_order_need_a_review(self, mock_create_shipment, mock_verify_payment):
        cases = {
            'less was paid': ({}, {'result': 100, 'amount': 10}),
            'the total changed': ({'total_payable': 200}, {'result': 100, 'amount': 1000}),
            'canceled': ({'status': Order.Status.CANCELED}, {'result': 100, 'amount': 1000}),
        }
        for track_id, (changes, answer) in cases.items():
            with self.subTest(track_id):
                Order.objects.update(**{'status': Order.Status.PENDING, 'total_payable': 100, **changes})
                payment = self.start_payment(track_id)
                mock_verify_payment.return_value = answer
                self.assertEqual(self.verify(track_id).status_code, 400)
                payment.refresh_from_db()
                self.order.refresh_from_db()
                self.assertEqual(payment.status, Payment.Status.REVIEW)
                self.assertNotEqual(self.order.payment_status, Order.PaymentStatus.SUCCESS)
        mock_create_shipment.assert_not_called()

    @patch('payment.gateways.ZibalGateway.verify_payment')
    @patch('shipping.tasks.create_postex_shipment_task.delay')
    def test_second_payment_of_a_paid_order_needs_a_review(self, mock_create_shipment, mock_verify_payment):
        self.start_payment('first')
        self.start_payment('second')
        mock_verify_payment.return_value = {'result': 100, 'amount': 1000}
        self.assertEqual(self.verify('first').status_code, 200)
        self.assertEqual(self.verify('second').status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.SUCCESS)
        self.assertEqual(Payment.objects.get(track_id='second').status, Payment.Status.REVIEW)
        mock_create_shipment.assert_called_once()

    def test_canceled_orders_and_orders_of_others_cannot_be_paid(self):
        url = reverse('payment:process', kwargs={'order_id': self.order.order_id})
        Order.objects.update(status=Order.Status.CANCELED)
        self.assertEqual(self.client.post(url).status_code, 400)
        stranger = User.objects.create_user(username='other', email='other@example.com', password='testpassword')
        self.client.force_authenticate(user=stranger)
        self.assertEqual(self.client.post(url).status_code, 404)

    @patch('payment.gateways.requests.post')
    def test_gateway_uses_a_timeout_and_does_not_log_the_merchant(self, post):
        post.return_value = Mock(json=lambda: {'result': 100, 'trackId': 5})
        with self.assertLogs('payment.gateways') as logs:
            self.assertEqual(ZibalGateway().create_payment_request(1000, self.order.pk, 'https://x')['trackId'], 5)
        self.assertIsNotNone(post.call_args.kwargs['timeout'])
        self.assertNotIn('test-merchant', ' '.join(logs.output))
        post.side_effect = requests.exceptions.ConnectionError
        self.assertIn('error', ZibalGateway().verify_payment('5'))
