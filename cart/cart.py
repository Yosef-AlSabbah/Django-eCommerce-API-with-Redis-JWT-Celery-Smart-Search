from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings

from coupons.models import Coupon
from shop.models import Product

CENT = Decimal('0.01')


class Cart:
    """
    Shopping cart stored in the session.

    The session holds product ids and quantities. Names, prices and stock are always read from the
    database, so the cart shows what the customer would really pay.
    """

    def __init__(self, request):
        self.session = request.session
        cart = self.session.get(settings.CART_SESSION_ID)
        if not cart:
            cart = self.session[settings.CART_SESSION_ID] = {}
        self.cart = cart
        self.coupon_id = self.session.get('coupon_id')
        self._products = None

    @property
    def products(self):
        """The products in the cart by id. Products that were deleted in the meantime are left out."""
        if self._products is None:
            products = Product.objects.filter(product_id__in=self.cart.keys()).prefetch_related(
                'category__attributes', 'tags', 'attributes__attribute'
            )
            self._products = {str(product.product_id): product for product in products}
        return self._products

    def add(self, product, quantity=1, override_quantity=False):
        """Add a product, or replace its quantity if `override_quantity` is set."""
        item = self.cart.setdefault(str(product.product_id), {'quantity': 0})
        item['quantity'] = quantity if override_quantity else item['quantity'] + quantity
        item['price'] = str(product.price)
        self.save()

    def quantity_of(self, product):
        return self.cart.get(str(product.product_id), {}).get('quantity', 0)

    def remove(self, product):
        if self.cart.pop(str(product.product_id), None) is not None:
            self.save()

    def __iter__(self):
        """Yield a dictionary with the product, price, quantity and total price of every item."""
        for product_id, item in self.cart.items():
            product = self.products.get(product_id)
            if product is not None:
                yield {
                    'product': product,
                    'quantity': item['quantity'],
                    'price': product.price,
                    'total_price': product.price * item['quantity'],
                }

    def __len__(self):
        """The total number of units in the cart."""
        return sum(item['quantity'] for item in self)

    def get_total_price(self):
        return sum((item['total_price'] for item in self), Decimal(0))

    def save(self):
        self.session.modified = True
        self._products = None

    def clear(self):
        """Remove the items and the coupon."""
        self.session.pop(settings.CART_SESSION_ID, None)
        self.session.pop('coupon_id', None)
        self.cart = {}
        self.coupon_id = None
        self.save()

    @property
    def coupon(self):
        """The coupon applied to this cart, or None. It may have expired since it was applied."""
        if self.coupon_id:
            return Coupon.objects.filter(id=self.coupon_id, active=True).first()
        return None

    def get_discount(self, coupon=None):
        """The discount given by `coupon`, or by the coupon applied to this cart."""
        coupon = coupon or self.coupon
        if coupon is None:
            return Decimal(0)
        discount = self.get_total_price() * coupon.discount / Decimal(100)
        return discount.quantize(CENT, rounding=ROUND_HALF_UP)

    def get_total_price_after_discount(self):
        return self.get_total_price() - self.get_discount()
