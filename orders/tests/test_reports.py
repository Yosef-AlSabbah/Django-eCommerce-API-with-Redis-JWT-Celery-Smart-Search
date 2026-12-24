from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from orders.models import Order, OrderItem
from orders.tests.test_orders import create_shop
from payment.models import Payment
from shop.models import Product, Review


class SalesReportTest(APITestCase):
    url = reverse('api-v1:sales-report')

    def setUp(self):
        create_shop(self)
        self.today = timezone.localdate()

    def sell(self, quantity, days_ago=0, status=Order.Status.PAID):
        order = Order.objects.create(user=self.user, status=status, shipping_cost=5)
        OrderItem.objects.create(order=order, product=self.product, quantity=quantity)
        order.calculate_total_payable()
        order.save()
        Order.objects.filter(pk=order.pk).update(order_date=timezone.now() - timedelta(days=days_ago))
        return order

    def test_only_staff_can_read_it(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_numbers(self):
        self.sell(1)
        self.sell(2, days_ago=1, status=Order.Status.DELIVERED)
        self.sell(4, days_ago=90)
        self.sell(8, status=Order.Status.PENDING)
        canceled = self.sell(8, status=Order.Status.CANCELED)
        Payment.objects.create(order=canceled, gateway='zibal', track_id='1', amount=805, refunded_amount=805)
        self.client.force_authenticate(self.staff)

        report = self.client.get(self.url).data
        self.assertEqual((report['orders'], report['revenue']), (2, '310.00'))
        self.assertEqual((report['average_order'], report['shipping']), ('155.00', '10.00'))
        self.assertEqual(report['refunds'], '805.00')
        self.assertEqual(
            [(day['orders'], day['revenue']) for day in report['timeline']], [(1, '205.00'), (1, '105.00')]
        )
        self.assertEqual(report['timeline'][-1]['period'], self.today.isoformat())
        best = report['best_sellers'][0]
        self.assertEqual((best['name'], best['units'], best['revenue']), ('Lamp', 3, '300.00'))

        start = self.today - timedelta(days=120)
        for period in ('week', 'month'):
            report = self.client.get(self.url, {'start': start, 'period': period}).data
            self.assertEqual(report['orders'], 3)
            self.assertEqual(sum(Decimal(entry['revenue']) for entry in report['timeline']), Decimal(715))

    def test_empty_and_invalid_periods(self):
        self.client.force_authenticate(self.staff)
        report = self.client.get(self.url, {'start': '2001-01-01', 'end': '2001-01-31'}).data
        self.assertEqual((report['orders'], report['average_order'], report['best_sellers']), (0, '0.00', []))
        for parameters in ({'start': '2002-01-01', 'end': '2001-01-01'}, {'start': '2001-01-01'}, {'period': 'hour'}):
            self.assertEqual(self.client.get(self.url, parameters).status_code, 400)


class DemoDataTest(APITestCase):
    def test_it_can_run_twice_and_be_cleared(self):
        for _ in range(2):
            call_command('populate_shop', '--no-images', stdout=StringIO())
        self.assertEqual((Product.objects.count(), Order.objects.count()), (12, 16))
        self.assertTrue(Review.objects.exists())
        call_command('populate_shop', '--clear', '--no-images', '--no-orders', stdout=StringIO())
        self.assertEqual((Product.objects.count(), Order.objects.count()), (12, 0))
