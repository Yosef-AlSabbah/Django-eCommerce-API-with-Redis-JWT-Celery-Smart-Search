from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from account.models import Address
from cart.cart import Cart
from coupons.models import Coupon
from orders.models import Order, OrderItem
from orders.services import create_order


class OrderItemSerializer(serializers.ModelSerializer):
    """
    Serializer for the OrderItem model.
    Provides detailed information about a product within an order.
    """

    product = serializers.SerializerMethodField()
    price = serializers.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        model = OrderItem
        fields = ('product', 'product_id', 'product_name', 'unit_price', 'quantity', 'price')

    @extend_schema_field(str)
    def get_product(self, item):
        return str(item.product) if item.product else item.product_name


class OrderSerializer(serializers.ModelSerializer):
    """
    Serializer for the Order model (read-only).
    Provides comprehensive details about an order, including its items.
    """

    items = OrderItemSerializer(many=True, read_only=True)
    user = serializers.StringRelatedField()
    address = serializers.SerializerMethodField()
    coupon = serializers.StringRelatedField()
    status = serializers.CharField(source='get_status_display')
    payment_status = serializers.CharField(source='get_payment_status_display')

    class Meta:
        model = Order
        fields = (
            'order_id',
            'user',
            'address',
            'order_date',
            'updated',
            'status',
            'coupon',
            'currency',
            'discount_amount',
            'payment_gateway',
            'payment_status',
            'shipping_cost',
            'shipping_provider',
            'shipping_tracking_code',
            'subtotal',
            'tax_amount',
            'total_payable',
            'items',
        )

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_address(self, order):
        if order.shipping_address:
            return '{full_address}, {city}, {province}'.format(**order.shipping_address)
        return str(order.address) if order.address else None


class OrderUpdateSerializer(serializers.ModelSerializer):
    """
    Changes that staff can make to an order.
    """

    class Meta:
        model = Order
        fields = (
            'status',
            'payment_status',
            'shipping_cost',
            'shipping_provider',
            'shipping_tracking_code',
            'shipping_status',
            'tax_amount',
        )
        extra_kwargs = {field: {'required': False} for field in fields}

    def to_internal_value(self, data):
        # Responses show the label of a status ("Paid"), so accept that as well as the value ("paid").
        data = data.copy()
        for field, choices in (('status', Order.Status), ('payment_status', Order.PaymentStatus)):
            if isinstance(data.get(field), str):
                labels = {label.lower(): value for value, label in choices.choices}
                data[field] = labels.get(data[field].lower(), data[field])
        return super().to_internal_value(data)

    def update(self, order, validated_data):
        order = super().update(order, validated_data)
        if {'shipping_cost', 'tax_amount'} & validated_data.keys():
            order.calculate_total_payable()
            order.save()
        return order

    def to_representation(self, order):
        return OrderSerializer(order, context=self.context).data


class OrderCreateSerializer(serializers.Serializer):
    """
    Serializer for creating a new order.
    Handles the logic of order creation from the user's cart.
    """

    address_id = serializers.IntegerField()
    coupon_code = serializers.CharField(required=False, allow_blank=True)

    def validate_address_id(self, value):
        """
        Validate that the address exists and belongs to the current user.
        """
        user = self.context['request'].user
        address = Address.objects.filter(id=value, user=user).first()
        if address is None:
            raise ValidationError('The selected address is invalid.')
        return address

    def validate(self, data):
        """
        Validate coupon against cart details.
        """
        cart = Cart(self.context['request'])
        coupon_code = data.get('coupon_code')

        if coupon_code:
            coupon = Coupon.objects.filter(code__iexact=coupon_code, active=True).first()
            if coupon is None:
                raise ValidationError({'coupon_code': 'The entered coupon is invalid.'})
        else:
            # Without a code in the request, use the coupon that was applied to the cart.
            coupon = cart.coupon

        if coupon is None:
            data['coupon'] = None
            return data

        error = coupon.get_error(cart.get_total_price())
        if error:
            raise ValidationError({'coupon_code': error})

        data['coupon'] = coupon
        return data

    def save(self, **kwargs):
        """Create the order from the cart."""
        request = self.context['request']
        return create_order(
            user=request.user,
            cart=Cart(request),
            address=self.validated_data['address_id'],
            coupon=self.validated_data['coupon'],
        )
