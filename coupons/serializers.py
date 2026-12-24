from rest_framework import serializers

from .models import Coupon


class CouponSerializer(serializers.ModelSerializer):
    class Meta:
        model = Coupon
        fields = [
            'code',
            'valid_from',
            'valid_to',
            'discount',
            'max_usage',
            'usage_count',
            'min_purchase_amount',
            'active',
        ]
        read_only_fields = ['usage_count']

    def validate(self, data):
        # A partial update contains only some of the fields; the others keep their current value.
        def value(field, default=None):
            return data.get(field, getattr(self.instance, field, default))

        if value('valid_from') >= value('valid_to'):
            raise serializers.ValidationError("`valid_from` must be earlier than `valid_to`.")
        if value('discount') <= 0:
            raise serializers.ValidationError("`discount` must be greater than zero.")
        if value('max_usage', 1) <= 0:
            raise serializers.ValidationError("`max_usage` must be a positive integer.")
        return data
