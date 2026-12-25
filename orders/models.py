import uuid
from decimal import ROUND_HALF_UP, Decimal

from django.contrib.auth import get_user_model
from django.db import models
from django.forms.models import model_to_dict

from account.models import Address
from coupons.models import Coupon
from shop.models import Product

User = get_user_model()


def round_money(amount):
    return Decimal(amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        PAID = 'paid', 'Paid'
        PROCESSING = 'processing', 'Processing'
        SHIPPED = 'shipped', 'Shipped'
        DELIVERED = 'delivered', 'Delivered'
        CANCELED = 'canceled', 'Canceled'

    class PaymentStatus(models.TextChoices):
        PENDING = 'pending', 'Pending'
        SUCCESS = 'success', 'Success'
        FAILED = 'failed', 'Failed'
        REFUNDED = 'refunded', 'Refunded'

    # The customer paid, and the order was not canceled.
    PAID_STATUSES = (Status.PAID, Status.PROCESSING, Status.SHIPPED, Status.DELIVERED)

    order_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, related_name='orders', on_delete=models.SET_NULL, null=True)
    address = models.ForeignKey(Address, related_name='orders', on_delete=models.SET_NULL, null=True, blank=True)
    order_date = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    coupon = models.ForeignKey(Coupon, related_name='orders', on_delete=models.SET_NULL, null=True, blank=True)
    currency = models.CharField(max_length=3, default='IRT')
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.0)
    payment_gateway = models.CharField(max_length=50, blank=True)
    payment_ref_id = models.CharField(max_length=100, blank=True)
    payment_status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    payment_track_id = models.CharField(max_length=100, blank=True)
    postex_shipment_id = models.CharField(max_length=100, blank=True)
    shipping_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0.0)
    shipping_label_url = models.URLField(blank=True)
    shipping_provider = models.CharField(max_length=50, blank=True)
    shipping_status = models.CharField(max_length=50, blank=True)
    shipping_tracking_code = models.CharField(max_length=100, blank=True)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0.0)
    tax_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.0)
    total_payable = models.DecimalField(max_digits=10, decimal_places=2, default=0.0)
    shipping_address = models.JSONField(
        default=dict,
        blank=True,
        editable=False,
        help_text="Copy of the address at the time of the order. It stays when the customer edits or deletes it.",
    )
    stock_reserved = models.BooleanField(
        default=False, editable=False, help_text="Whether the items were already taken from the stock."
    )

    idempotency_key = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        editable=False,
        help_text='Sent by the client. A repeated request with the same key returns this order.',
    )

    class Meta:
        verbose_name = "Order"
        verbose_name_plural = "Orders"
        indexes = [
            models.Index(fields=['user']),
            models.Index(fields=['-order_date']),
        ]
        ordering = ["-order_date"]
        constraints = [
            models.UniqueConstraint(fields=['user', 'idempotency_key'], name='unique_user_idempotency_key'),
        ]

    def save(self, *args, **kwargs):
        if self.address and not self.shipping_address:
            self.shipping_address = model_to_dict(self.address, exclude=['id', 'user'])
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = {*kwargs['update_fields'], 'shipping_address'}
        super().save(*args, **kwargs)

    def get_total_cost_before_discount(self):
        """
        Calculate the total cost of all items in the order before applying any discounts.

        Returns:
            Decimal: The total cost of all order items.
        """
        return sum((item.price for item in self.items.all()), Decimal(0))

    def get_discount(self):
        """
        Calculate the discount amount for the order based on the associated coupon.

        Returns:
            Decimal: The discount amount. Returns 0 if no coupon is applied.
        """
        total_cost = self.get_total_cost_before_discount()
        if self.coupon:
            return round_money(total_cost * self.coupon.discount / Decimal(100))
        return Decimal(0)

    @property
    def total_price(self):
        """
        Calculate the total price of the order after applying any discounts.

        Returns:
            Decimal: The total price, which is the total cost of all order items minus the discount.
        """
        total_cost = self.get_total_cost_before_discount()
        return total_cost - self.get_discount()

    def calculate_total_payable(self):
        """
        Calculates the final amount to be paid by the user.
        """
        self.subtotal = self.get_total_cost_before_discount()
        self.discount_amount = self.get_discount()
        # A new order still has the default 0.0, which is not a Decimal.
        total = self.subtotal - self.discount_amount + Decimal(self.shipping_cost) + Decimal(self.tax_amount)
        self.total_payable = total
        return self.total_payable

    def __str__(self):
        return f"Order: {self.order_id} by {self.user.username if self.user else 'Deleted User'}"


class OrderStatusChange(models.Model):
    """One step in the history of an order."""

    order = models.ForeignKey(Order, related_name='history', on_delete=models.CASCADE)
    status = models.CharField(max_length=20, choices=Order.Status.choices)
    note = models.CharField(max_length=255, blank=True)
    user = models.ForeignKey(
        User,
        related_name='+',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text='Who made the change. Empty for changes made by the system.',
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Order status change'
        ordering = ['created', 'pk']

    def __str__(self):
        return f'{self.order_id}: {self.get_status_display()}'


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name='items', on_delete=models.CASCADE)
    # An order keeps its items when a seller deletes the product.
    product = models.ForeignKey(Product, related_name='order_items', on_delete=models.SET_NULL, null=True)
    product_name = models.CharField(max_length=100, blank=True, editable=False)
    unit_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, editable=False, help_text="Price of one unit when it was ordered."
    )
    quantity = models.PositiveSmallIntegerField(default=1)

    class Meta:
        verbose_name = "Order Item"
        verbose_name_plural = "Order Items"
        indexes = [
            models.Index(fields=['order']),
            models.Index(fields=['product']),
        ]
        ordering = ["order"]

    @property
    def price(self):
        unit_price = self.unit_price
        if unit_price is None:
            unit_price = self.product.price if self.product else Decimal(0)
        return unit_price * self.quantity

    def save(self, *args, **kwargs):
        self.remember_product()
        super().save(*args, **kwargs)

    def remember_product(self):
        """Copy the name and price, so that later changes to the product do not change the order."""
        if self.product:
            self.product_name = self.product_name or self.product.name
            if self.unit_price is None:
                self.unit_price = self.product.price

    def __str__(self):
        return f"Order Item: {self.product_name} (Order ID: {self.order_id})"
