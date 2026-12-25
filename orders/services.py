"""Creating and paying for orders. Everything that changes stock, coupons or money goes through here."""

import logging

from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import ValidationError

from coupons.models import Coupon
from shop.models import Product

from .models import Order, OrderItem, round_money
from .tasks import send_order_confirmation_email

logger = logging.getLogger(__name__)


class InsufficientStock(Exception):
    def __init__(self, product_name):
        self.product_name = product_name
        super().__init__(f"Not enough stock for {product_name}.")


def take_stock(quantities):
    """
    Take units from the stock and return the locked products by id.

    `quantities` maps product ids to numbers of units. Must run in a transaction. Rows are locked in the
    same order everywhere, so that concurrent orders wait for each other instead of blocking forever.
    """
    products = {
        product.pk: product for product in Product.objects.select_for_update().filter(pk__in=quantities).order_by('pk')
    }
    for product_id, quantity in quantities.items():
        product = products.get(product_id)
        if product is None or product.stock < quantity:
            raise InsufficientStock(product.name if product else 'a product that is no longer available')
        product.stock -= quantity
    Product.objects.bulk_update(products.values(), ['stock'])
    return products


def order_quantities(order):
    """The number of ordered units by product id."""
    quantities = {}
    for item in order.items.all():
        if item.product_id is None:
            raise InsufficientStock(item.product_name)
        quantities[item.product_id] = quantities.get(item.product_id, 0) + item.quantity
    return quantities


def reserve_stock(order):
    """Take the items of an order from the stock, unless that has already happened."""
    if not order.stock_reserved:
        take_stock(order_quantities(order))
        order.stock_reserved = True


def use_coupon(coupon, subtotal):
    """Count one use of the coupon. The row is locked, so the usage limit also holds for concurrent orders."""
    coupon = Coupon.objects.select_for_update().get(pk=coupon.pk)
    error = coupon.get_error(subtotal)
    if error:
        raise ValidationError({'coupon_code': error})
    coupon.increment_usage_count()
    return coupon


@transaction.atomic
def create_order(user, cart, address, coupon=None):
    """Create an order from the cart, take the items from the stock and empty the cart."""
    quantities = {item['product'].pk: item['quantity'] for item in cart}
    if not quantities:
        raise ValidationError('Your cart is empty.')

    try:
        products = take_stock(quantities)
    except InsufficientStock as error:
        raise ValidationError(str(error)) from error

    items = [OrderItem(product=products[product_id], quantity=quantity) for product_id, quantity in quantities.items()]
    for item in items:
        item.remember_product()
    subtotal = sum(item.price for item in items)
    if coupon:
        coupon = use_coupon(coupon, subtotal)

    order = Order.objects.create(
        user=user,
        address=address,
        coupon=coupon,
        shipping_cost=round_money(settings.SHIPPING_FLAT_RATE),
        tax_amount=round_money(subtotal * settings.TAX_RATE),
        stock_reserved=True,
    )
    for item in items:
        item.order = order
    OrderItem.objects.bulk_create(items)
    order.calculate_total_payable()
    order.save()

    cart.clear()
    # A mail server or queue that is down must not make a finished order look like a failure.
    transaction.on_commit(lambda: send_order_confirmation_email.delay(str(order.pk)), robust=True)
    return order
