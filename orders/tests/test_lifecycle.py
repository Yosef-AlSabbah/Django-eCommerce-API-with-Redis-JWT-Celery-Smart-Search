from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from orders.models import Order, OrderItem
from orders.services import cancel_unpaid_orders
from orders.tests.test_orders import create_coupon, create_shop, order, run_together
from payment.models import Payment
from shipping.tasks import create_postex_shipment_task


class LifecycleTestCase(APITestCase):
    def setUp(self):
        create_shop(self)
        self.client.force_authenticate(self.user)

    def place(self, quantity=2, **data):
        response = order(self.client, self.product, self.address, quantity=quantity, **data)
        self.assertEqual(response.status_code, 201, response.data)
        return Order.objects.get(pk=response.data['order_id'])

    def pay(self, placed, track_id='1'):
        payment = Payment.objects.create(order=placed, gateway='zibal', track_id=track_id, amount=placed.total_payable)
        with patch('payment.gateways.ZibalGateway.verify_payment', return_value={'result': 100, 'refNumber': 7}):
            return payment, self.client.get(reverse('payment:verify'), {'trackId': track_id})

    def url(self, name, placed):
        return reverse(f'api-v1:order-{name}', kwargs={'pk': placed.pk})

    def assertStock(self, stock):
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, stock)


class CancelTest(LifecycleTestCase):
    def test_a_customer_cancels_an_unpaid_order(self):
        coupon = create_coupon()
        placed = self.place(coupon_code='TEN')
        self.assertStock(8)
        for _ in range(2):  # The second request changes nothing.
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(self.url('cancel', placed), {'reason': 'Wrong size'})
            self.assertEqual(response.status_code, 200)
        self.assertStock(10)
        coupon.refresh_from_db()
        self.assertEqual(coupon.usage_count, 0)
        self.assertEqual(
            [(change['status'], change['note']) for change in response.data['history']],
            [('Pending', ''), ('Canceled', 'Wrong size')],
        )
        self.assertEqual([message.subject for message in mail.outbox], [f'Order nr. {placed.pk}: Canceled'])

    def test_a_canceled_order_stays_canceled(self):
        placed = self.place()
        self.client.post(self.url('cancel', placed))
        _, response = self.pay(placed)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Payment.objects.get().status, Payment.Status.REVIEW)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.patch(self.url('detail', placed), {'status': 'paid'}).status_code, 400)
        self.assertStock(10)

    def test_customers_cannot_cancel_what_is_being_shipped(self):
        placed = self.place()
        self.client.force_authenticate(self.staff)
        self.client.patch(self.url('detail', placed), {'status': 'shipped'})
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post(self.url('cancel', placed)).status_code, 400)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.post(self.url('cancel', placed)).status_code, 200)
        self.assertStock(8)  # The items are on their way, not in the warehouse.

    def test_other_customers_cannot_cancel(self):
        placed = self.place()
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.post(self.url('cancel', placed)).status_code, 404)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(self.url('cancel', placed)).status_code, 401)


class RefundTest(LifecycleTestCase):
    def test_a_paid_order_is_canceled_and_refunded(self):
        placed = self.place()
        payment, response = self.pay(placed)
        self.assertEqual(response.status_code, 200)
        self.client.post(self.url('cancel', placed))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REVIEW)

        url = self.url('refund', placed)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.post(url, {'amount': '10000'}).status_code, 400)
        self.assertEqual(self.client.post(url, {'amount': '-1'}).status_code, 400)
        response = self.client.post(url, {'amount': '33.00', 'note': 'Bank 5'})
        self.assertEqual(response.data['payment_status'], 'Success')
        self.assertEqual(response.data['history'][-1]['note'], 'Refunded 33.00 IRT: Bank 5')
        response = self.client.post(url)
        self.assertEqual(response.data['payment_status'], 'Refunded')
        self.assertEqual(self.client.post(url).status_code, 400)
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.refunded_amount), (Payment.Status.REFUNDED, payment.amount))

    def test_a_second_payment_can_be_refunded_alone(self):
        placed = self.place()
        first, _ = self.pay(placed)
        second, response = self.pay(placed, track_id='2')
        self.assertEqual(response.status_code, 400)
        self.client.force_authenticate(self.staff)
        url = self.url('refund', placed)
        self.assertEqual(self.client.post(url).status_code, 400)
        response = self.client.post(url, {'payment_id': second.pk})
        self.assertEqual((response.data['payment_status'], response.data['status']), ('Success', 'Paid'))
        self.assertEqual(self.client.post(url, {'payment_id': first.pk}).data['payment_status'], 'Refunded')

    def test_orders_with_payments_cannot_be_deleted(self):
        paid, unpaid = self.place(), self.place()
        self.pay(paid)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.delete(self.url('detail', paid)).status_code, 400)
        self.assertStock(6)
        self.assertEqual(self.client.delete(self.url('detail', unpaid)).status_code, 204)
        self.assertStock(8)


class UnpaidOrderTest(LifecycleTestCase):
    @override_settings(UNPAID_ORDER_HOURS=24)
    def test_only_old_unpaid_orders_are_canceled(self):
        old, new, paying, paid = (self.place(quantity=1) for _ in range(4))
        self.pay(paid)
        Order.objects.exclude(pk=new.pk).update(order_date=timezone.now() - timedelta(hours=25))
        payment = Payment.objects.create(order=paying, gateway='zibal', track_id='9', amount=1)
        self.assertEqual(cancel_unpaid_orders(), 1)
        self.assertStock(7)
        old.refresh_from_db()
        self.assertEqual(old.status, Order.Status.CANCELED)
        self.assertEqual(old.history.last().note, 'Not paid in time')

        Payment.objects.filter(pk=payment.pk).update(created=timezone.now() - timedelta(hours=2))
        self.assertEqual(cancel_unpaid_orders(), 1)

    @override_settings(UNPAID_ORDER_HOURS=24)
    def test_new_payments_do_not_keep_an_order_forever(self):
        order = self.place()
        Payment.objects.create(order=order, gateway='zibal', track_id='9', amount=1)
        Order.objects.update(order_date=timezone.now() - timedelta(hours=27))
        self.assertEqual(cancel_unpaid_orders(), 1)

    @override_settings(UNPAID_ORDER_HOURS=24, MAX_UNPAID_ORDERS=1)
    def test_orders_from_before_the_history_are_left_alone(self):
        order = self.place(quantity=1)
        order.history.all().delete()
        Order.objects.update(order_date=timezone.now() - timedelta(days=99))
        self.assertEqual(cancel_unpaid_orders(), 0)
        self.assertStock(9)
        self.place(quantity=1)

    @override_settings(MAX_UNPAID_ORDERS=1)
    def test_unpaid_orders_are_limited(self):
        order = self.place(quantity=1)
        with self.assertRaisesMessage(AssertionError, '400'):
            self.place(quantity=1)
        self.assertStock(9)
        self.pay(order)
        self.place(quantity=1)

    @override_settings(UNPAID_ORDER_HOURS=0)
    def test_it_can_be_turned_off(self):
        self.place()
        Order.objects.update(order_date=timezone.now() - timedelta(days=99))
        self.assertEqual(cancel_unpaid_orders(), 0)


class LowStockTest(LifecycleTestCase):
    @override_settings(LOW_STOCK_THRESHOLD=5)
    def test_the_seller_is_told_once(self):
        for quantity, messages in ((4, 0), (1, 1), (1, 0)):
            mail.outbox.clear()
            with self.captureOnCommitCallbacks(execute=True):
                self.place(quantity=quantity)
            alerts = [message for message in mail.outbox if message.subject == 'Low stock']
            self.assertEqual(len(alerts), messages)
        self.assertStock(4)


class IdempotencyTest(LifecycleTestCase):
    def test_a_repeated_request_returns_the_same_order(self):
        url = reverse('api-v1:order-list')
        add = reverse('api-v1:cart-add', kwargs={'product_id': self.product.pk})
        self.client.post(add, {'quantity': 2})
        first = self.client.post(url, {'address_id': self.address.pk}, HTTP_IDEMPOTENCY_KEY='a')
        self.client.post(add, {'quantity': 1})
        again = self.client.post(url, {'address_id': self.address.pk}, HTTP_IDEMPOTENCY_KEY='a')
        self.assertEqual((first.status_code, again.status_code), (201, 201))
        self.assertEqual(first.data['order_id'], again.data['order_id'])
        self.assertStock(8)
        other = self.client.post(url, {'address_id': self.address.pk}, HTTP_IDEMPOTENCY_KEY='b')
        self.assertNotEqual(first.data['order_id'], other.data['order_id'])
        too_long = self.client.post(url, {'address_id': self.address.pk}, HTTP_IDEMPOTENCY_KEY='x' * 101)
        self.assertEqual(too_long.status_code, 400)

    def test_keys_of_different_customers_do_not_mix(self):
        self.place()
        Order.objects.update(idempotency_key='a')
        self.client.force_authenticate(self.other)
        response = self.client.post(reverse('api-v1:order-list'), {'address_id': 1}, HTTP_IDEMPOTENCY_KEY='a')
        self.assertEqual(response.status_code, 400)


@skipUnlessDBFeature('has_select_for_update')
class ConcurrentIdempotencyTest(TransactionTestCase):
    def test_simultaneous_requests_create_one_order(self):
        create_shop(self, stock=2)
        clients = []
        for _ in range(3):
            client = APIClient()
            client.force_authenticate(self.user)
            client.post(reverse('api-v1:cart-add', kwargs={'product_id': self.product.pk}), {'quantity': 1})
            clients.append(client)
        answers = run_together(
            lambda client: client.post(
                reverse('api-v1:order-list'), {'address_id': self.address.pk}, HTTP_IDEMPOTENCY_KEY='a'
            ).data.get('order_id'),
            clients,
        )
        self.assertEqual(answers, [str(Order.objects.get().pk)] * 3)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 1)


class OrderAdminTest(LifecycleTestCase):
    def test_status_changes_in_the_admin_site(self):
        self.staff.is_superuser = True
        self.staff.save()
        self.client.force_authenticate(None)
        placed = self.place_as_customer()
        self.client.force_login(self.staff)
        url = f'/admin/orders/order/{placed.pk}/change/'
        form = self.client.get(url).context['adminform'].form
        data = {name: form[name].value() or '' for name in form.fields}
        item = placed.items.get()
        data |= {
            'items-TOTAL_FORMS': 1,
            'items-INITIAL_FORMS': 1,
            'items-0-id': item.pk,
            'items-0-order': placed.pk,
            'items-0-product': self.product.pk,
            'items-0-quantity': 2,
            'payments-TOTAL_FORMS': 0,
            'payments-INITIAL_FORMS': 0,
            'history-TOTAL_FORMS': 0,
            'history-INITIAL_FORMS': 0,
            'status': 'canceled',
        }
        self.assertEqual(self.client.post(url, data).status_code, 302)
        placed.refresh_from_db()
        self.assertEqual((placed.status, placed.history.last().user), ('canceled', self.staff))
        self.assertStock(10)
        self.assertContains(self.client.post(url, data | {'status': 'paid'}), 'cannot be opened again')
        self.assertEqual(self.client.get('/admin/orders/order/').status_code, 200)

    def place_as_customer(self):
        client = APIClient()
        client.force_authenticate(self.user)
        return Order.objects.get(pk=order(client, self.product, self.address, quantity=2).data['order_id'])


class ShipmentRaceTest(LifecycleTestCase):
    def test_an_order_canceled_during_shipment_creation_stays_canceled(self):
        placed = self.place()
        self.pay(placed)

        def cancel_meanwhile(*args):
            self.client.post(self.url('cancel', placed))
            return {'data': [{'id': 1, 'tracking_code': 'T'}]}

        for answer, note in (({}, 'The shipment was canceled too.'), ({'error': 'x'}, 'Please check it.')):
            Order.objects.update(status=Order.Status.PAID, postex_shipment_id='')
            provider = 'shipping.providers.PostexShippingProvider'
            with (
                patch(f'{provider}.create_shipment', side_effect=cancel_meanwhile),
                patch(f'{provider}.cancel_shipment', return_value=answer) as cancel,
            ):
                create_postex_shipment_task(str(placed.pk))
            cancel.assert_called_once_with('T')
            placed.refresh_from_db()
            self.assertEqual((placed.status, placed.shipping_tracking_code), (Order.Status.CANCELED, 'T'))
            self.assertIn(note, placed.history.last().note)


class ManualOrderTest(LifecycleTestCase):
    def test_stock_is_taken_when_staff_mark_an_order_as_paid(self):
        placed = Order.objects.create(user=self.user)
        OrderItem.objects.create(order=placed, product=self.product, quantity=11)
        self.client.force_authenticate(self.staff)
        url = self.url('detail', placed)
        self.assertEqual(self.client.patch(url, {'status': 'paid'}).status_code, 400)
        placed.items.update(quantity=3)
        self.assertEqual(self.client.patch(url, {'status': 'paid'}).status_code, 200)
        self.assertStock(7)
        self.assertEqual(Order.objects.get().payment_status, Order.PaymentStatus.PENDING)
        self.assertEqual(self.product.price, Decimal(100))
