from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from shop.serializers import ProductSerializer


class CartSerializer(serializers.Serializer):
    class CartItemSerializer(serializers.Serializer):
        product = ProductSerializer()
        quantity = serializers.IntegerField(min_value=1)  # Ensure quantity is at least 1
        total_price = serializers.DecimalField(max_digits=10, decimal_places=2)

    items = CartItemSerializer(many=True)
    coupon = serializers.SerializerMethodField()
    total_price = serializers.SerializerMethodField()

    @extend_schema_field(serializers.DictField(child=serializers.CharField(), allow_null=True))
    def get_coupon(self, obj):
        """
        Get the coupon code and discount applied to the cart.
        """
        coupon = obj.get('coupon')
        return {"code": coupon.code, "discount": coupon.discount} if coupon else None

    @extend_schema_field(serializers.DictField(child=serializers.DecimalField(max_digits=10, decimal_places=2)))
    def get_total_price(self, obj):
        """
        Calculate the final total price with and without the discount.
        """
        total_price = obj['total_price']
        return {"without_discount": total_price, "with_discount": total_price - obj.get('discount', 0)}


class AddToCartSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, default=1)
    override = serializers.BooleanField(default=False)
