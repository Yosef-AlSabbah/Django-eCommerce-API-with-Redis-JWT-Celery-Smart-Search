from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.test import skipUnlessDBFeature
from django.urls import reverse

from orders.models import Order
from shop.models import Product
from shop.recommender import Recommender
from shop.tests.test_catalogue import CatalogueTestCase
from shop.utils import search_products


class SearchTest(CatalogueTestCase):
    def setUp(self):
        super().setUp()
        self.product('Desk lamp', description='Light for reading')
        self.product('Reading glasses', description='Sharper letters')
        self.product('Smartphone', description='With a camera')
        self.product('Running shoes', description='For long distances')

    def find(self, term):
        return [product.name for product in search_products(Product.objects.all(), term)]

    def test_all_databases_find_parts_of_names_and_descriptions(self):
        self.assertEqual(self.find('phone'), ['Smartphone'])
        self.assertEqual(self.find('camera'), ['Smartphone'])
        self.assertEqual(self.find('lam'), ['Desk lamp'])
        self.assertEqual(len(self.find('')), 4)
        self.assertEqual(len(self.find(None)), 4)

    def test_special_characters_are_harmless(self):
        for term in ("'", "lamp'", '&|!:*()', "\\", '\x00', '%', 'a & | b', "lamp:*'; --", '😀'):
            with self.subTest(term):
                response = self.client.get(self.list_url, {'search': term})
                self.assertEqual(response.status_code, 200)

    @skipUnlessDBFeature('has_select_for_update_skip_locked')
    def test_postgresql_knows_words_and_forgives_mistakes(self):
        self.assertEqual(self.find('reading'), ['Reading glasses', 'Desk lamp'])  # The name counts more.
        self.assertEqual(self.find('shoe running'), ['Running shoes'])
        self.assertEqual(self.find('smartfone'), ['Smartphone'])
        self.assertEqual(self.find('zzzzzz'), [])

    @skipUnlessDBFeature('has_select_for_update_skip_locked')
    def test_postgresql_uses_the_indexes(self):
        with connection.cursor() as cursor:
            cursor.execute('SET LOCAL enable_seqscan = off')
        plan = search_products(Product.objects.all(), 'lamp').explain()
        self.assertIn('shop_product_search', plan)
        self.assertIn('shop_product_name_trigram', plan)


class WishlistTest(CatalogueTestCase):
    def test_wishlist(self):
        lamp, vase = self.product('Lamp'), self.product('Vase', stock=0)
        url = reverse('api-v1:wishlist-list')
        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_authenticate(self.buyer)
        for product, status in ((lamp, 201), (vase, 201), (lamp, 200)):
            self.assertEqual(self.client.post(url, {'product_id': product.pk}).status_code, status)
        self.assertEqual(self.client.post(url, {'product_id': 'x'}).status_code, 400)
        names = [item['product']['name'] for item in self.client.get(url).data['data']]
        self.assertEqual(names, ['Vase', 'Lamp'])

        detail = reverse('api-v1:wishlist-detail', args=[lamp.pk])
        self.client.force_authenticate(self.seller)
        self.assertEqual(self.client.get(url).data['data'], [])
        self.assertEqual(self.client.delete(detail).status_code, 404)
        self.client.force_authenticate(self.buyer)
        self.assertEqual(self.client.delete(detail).status_code, 204)
        self.assertEqual(len(self.client.get(url).data['data']), 1)


class RecommendationsTest(CatalogueTestCase):
    url = '/api/v1/products/recommendations/'

    def shown(self):
        return [product['name'] for product in self.client.get(self.url).data]

    def test_popular_products_for_strangers(self):
        lamp, vase = self.product('Lamp'), self.product('Vase')
        self.product('Sold out', stock=0)
        self.order(lamp)
        self.order(vase, status=Order.Status.CANCELED)
        self.assertEqual(self.shown(), ['Lamp', 'Vase'])
        self.assertEqual(Recommender().suggest_for_user(AnonymousUser(), max_results=1), [lamp])

    def test_what_goes_with_the_orders_wishlist_and_cart(self):
        lamp, bulb, vase, flower, best = (self.product(name) for name in ('Lamp', 'Bulb', 'Vase', 'Flower', 'Best'))
        self.order(lamp, bulb, user=self.seller)
        self.order(vase, flower, user=self.seller)
        for _ in range(3):
            self.order(best, user=self.seller)

        self.client.post(reverse('api-v1:cart-add', args=[lamp.pk]), {'quantity': 1})
        self.assertEqual(self.shown()[:2], ['Bulb', 'Best'])
        self.assertNotIn('Lamp', self.shown())

        self.client.force_authenticate(self.buyer)
        self.buyer.wishlist.create(product=vase)
        self.assertEqual({*self.shown()[:2]}, {'Bulb', 'Flower'})
        self.order(bulb)
        self.assertNotIn('Bulb', self.shown())
