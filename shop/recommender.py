from django.core.cache import cache
from django.db.models import Count

from .models import Product

CACHE_SECONDS = 60 * 60


class Recommender:
    """
    Suggest products that were bought together with others.

    The orders in the database are the only source, so there is nothing to keep in sync. Results are
    cached because popular products appear in many orders.
    """

    def suggest_products_for(self, products, max_results=6):
        """Return products that are in stock, the ones bought together most often first."""
        product_ids = sorted(str(product.product_id) for product in products)
        if not product_ids:
            return []

        suggested_ids = self.get_bought_together(product_ids)
        found = Product.objects.with_details().filter(stock__gt=0).in_bulk(suggested_ids)
        return [found[product_id] for product_id in suggested_ids if product_id in found][:max_results]

    def suggest_for_user(self, user, cart_product_ids=(), max_results=10):
        """
        Suggest products to somebody who has bought, saved or put something in the cart, and popular
        ones to everybody else.
        """
        from orders.models import Order

        known = {str(product_id) for product_id in cart_product_ids}
        if user.is_authenticated:
            bought = Product.objects.filter(
                order_items__order__user=user, order_items__order__status__in=Order.PAID_STATUSES
            ).order_by('-order_items__order__order_date')
            known.update(map(str, bought.values_list('pk', flat=True)[:50]))
            known.update(map(str, user.wishlist.values_list('product', flat=True)[:50]))

        suggested_ids = self.get_bought_together(sorted(known)) if known else []
        found = Product.objects.with_details().filter(stock__gt=0).in_bulk(suggested_ids)
        products = [found[product_id] for product_id in suggested_ids if product_id in found][:max_results]
        shown = known | {str(product.pk) for product in products}
        popular = Product.in_stock.with_details().by_popularity().exclude(pk__in=shown)
        return [*products, *popular[: max_results - len(products)]]

    def get_bought_together(self, product_ids, limit=50):
        from orders.models import Order, OrderItem

        # Long lists make long keys, so only single products are cached.
        cache_key = f'bought_together:{product_ids[0]}' if len(product_ids) == 1 else None
        suggested_ids = cache.get(cache_key) if cache_key else None
        if suggested_ids is None:
            orders = Order.objects.filter(status__in=Order.PAID_STATUSES, items__product__in=product_ids)
            suggested_ids = list(
                OrderItem.objects.filter(order__in=orders, product__isnull=False)
                .exclude(product__in=product_ids)
                .values('product')
                .annotate(times=Count('order', distinct=True))
                .order_by('-times', 'product')
                .values_list('product', flat=True)[:limit]
            )
            if cache_key:
                cache.set(cache_key, suggested_ids, CACHE_SECONDS)
        return suggested_ids
