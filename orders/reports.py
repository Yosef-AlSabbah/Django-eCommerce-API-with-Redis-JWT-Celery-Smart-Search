"""Sales reports for staff."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, DateField, DecimalField, F, Sum
from django.db.models.functions import Coalesce, TruncDay, TruncMonth, TruncWeek
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from payment.models import Payment

from .models import Order, OrderItem

PERIODS = {'day': TruncDay, 'week': TruncWeek, 'month': TruncMonth}
MAX_DAYS = 366 * 2
MONEY = DecimalField(max_digits=14, decimal_places=2)


class ReportParameters(serializers.Serializer):
    start = serializers.DateField(required=False, help_text='First day. Default: 30 days before the end.')
    end = serializers.DateField(required=False, help_text='Last day. Default: today.')
    period = serializers.ChoiceField(choices=list(PERIODS), default='day')
    top = serializers.IntegerField(min_value=1, max_value=100, default=10, help_text='Number of best sellers.')

    def validate(self, data):
        data.setdefault('end', timezone.localdate())
        data.setdefault('start', data['end'] - timedelta(days=30))
        if data['start'] > data['end']:
            raise serializers.ValidationError({'start': 'The first day has to be before the last day.'})
        if (data['end'] - data['start']).days > MAX_DAYS:
            raise serializers.ValidationError({'start': 'A report covers up to two years.'})
        return data


class TotalsSerializer(serializers.Serializer):
    orders = serializers.IntegerField()
    revenue = serializers.DecimalField(max_digits=14, decimal_places=2)


class TimelineSerializer(TotalsSerializer):
    period = serializers.DateField()


class BestSellerSerializer(serializers.Serializer):
    product_id = serializers.UUIDField(allow_null=True)
    name = serializers.CharField()
    units = serializers.IntegerField()
    revenue = serializers.DecimalField(max_digits=14, decimal_places=2)


class SalesReportSerializer(TotalsSerializer):
    start = serializers.DateField()
    end = serializers.DateField()
    average_order = serializers.DecimalField(max_digits=14, decimal_places=2)
    discounts = serializers.DecimalField(max_digits=14, decimal_places=2)
    tax = serializers.DecimalField(max_digits=14, decimal_places=2)
    shipping = serializers.DecimalField(max_digits=14, decimal_places=2)
    refunds = serializers.DecimalField(max_digits=14, decimal_places=2, help_text='Not subtracted from the revenue.')
    timeline = TimelineSerializer(many=True)
    best_sellers = BestSellerSerializer(many=True)


def total(field):
    return Coalesce(Sum(field), Decimal(0), output_field=MONEY)


def get_sales_report(start, end, period='day', top=10):
    """
    Numbers about the orders placed from `start` to `end`, both included, that were paid and not canceled.
    """
    placed = Order.objects.filter(order_date__date__gte=start, order_date__date__lte=end)
    sales = placed.filter(status__in=Order.PAID_STATUSES)
    totals = sales.aggregate(
        orders=Count('pk'),
        revenue=total('total_payable'),
        discounts=total('discount_amount'),
        tax=total('tax_amount'),
        shipping=total('shipping_cost'),
    )
    return {
        'start': start,
        'end': end,
        **totals,
        'average_order': totals['revenue'] / totals['orders'] if totals['orders'] else Decimal(0),
        'refunds': Payment.objects.filter(order__in=placed).aggregate(sum=total('refunded_amount'))['sum'],
        'timeline': sales.annotate(period=PERIODS[period]('order_date', output_field=DateField()))
        .order_by('period')
        .values('period')
        .annotate(orders=Count('pk'), revenue=total('total_payable')),
        'best_sellers': OrderItem.objects.filter(order__in=sales)
        .order_by()
        .values('product_id', name=F('product_name'))
        .annotate(
            units=Sum('quantity'),
            revenue=Coalesce(Sum(F('unit_price') * F('quantity'), output_field=MONEY), Decimal(0), output_field=MONEY),
        )
        .order_by('-units', 'name')[:top],
    }


class SalesReportAPIView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        operation_id='sales_report',
        description='Sales in a period, for staff. Counts orders that were paid and not canceled.',
        tags=['Reports'],
        parameters=[ReportParameters],
        responses=SalesReportSerializer,
    )
    def get(self, request):
        parameters = ReportParameters(data=request.query_params)
        parameters.is_valid(raise_exception=True)
        return Response(SalesReportSerializer(get_sales_report(**parameters.validated_data)).data)
