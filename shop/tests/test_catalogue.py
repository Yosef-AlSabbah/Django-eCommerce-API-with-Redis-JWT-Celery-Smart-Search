from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from orders.models import Order, OrderItem
from shop.models import Attribute, Category, Product, Review
from shop.recommender import Recommender

User = get_user_model()
LOCAL_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'catalogue'}}


class CatalogueTestCase(APITestCase):
    def setUp(self):
        self.seller = User.objects.create_user('seller@example.com', 'pw', username='seller')
        self.buyer = User.objects.create_user('buyer@example.com', 'pw', username='buyer')
        self.category = Category.objects.create(name='Home')
        self.list_url = reverse('api-v1:product-list')

    def product(self, name, **fields):
        fields = {'price': 10, 'stock': 5, 'category': self.category, 'user': self.seller, **fields}
        return Product.objects.create(name=name, **fields)

    def order(self, *products, user=None, status=Order.Status.PAID):
        order = Order.objects.create(user=user or self.buyer, status=status)
        for product in products:
            OrderItem.objects.create(order=order, product=product)
        return order

    def names(self, **params):
        return [product['name'] for product in self.client.get(self.list_url, params).data['data']]


class ProductTest(CatalogueTestCase):
    def test_sold_out_products_are_hidden_in_the_list_but_can_be_restocked(self):
        lamp = self.product('Lamp', stock=0)
        self.assertEqual(self.names(), [])
        self.assertEqual(self.client.get(lamp.get_absolute_url()).data['stock'], 0)

        self.client.force_authenticate(self.seller)
        self.assertEqual(self.client.patch(lamp.get_absolute_url(), {'stock': 3}).status_code, 200)
        self.assertEqual(self.names(), ['Lamp'])

    @override_settings(CACHES=LOCAL_CACHE)
    def test_changes_are_visible_at_once(self):
        lamp = self.product('Lamp')
        self.client.get(lamp.get_absolute_url())
        Product.objects.update(price=99)
        self.assertEqual(self.client.get(lamp.get_absolute_url()).data['price'], '99.00')

        categories = reverse('api-v1:category-list')
        self.client.get(categories)
        Category.objects.create(name='Garden')
        self.assertEqual(len(self.client.get(categories).data['data']), 2)
        self.assertEqual(len(self.client.get(categories, {'page_size': 1}).data['data']), 1)

    def test_the_client_can_order_search_results(self):
        self.product('Lamp', price=30)
        self.product('Lamp shade', price=10)
        self.assertEqual(self.names(search='lamp', ordering='price'), ['Lamp shade', 'Lamp'])
        self.assertEqual(self.names(search='lamp', ordering='-price'), ['Lamp', 'Lamp shade'])

    def test_filters_for_category_and_tag(self):
        lamp = self.product('Lamp')
        lamp.tags.add('light', 'lightweight')
        self.product('Spade', category=Category.objects.create(name='Garden'))
        self.assertEqual(self.names(category='garden'), ['Spade'])
        self.assertEqual(self.names(tag='light'), ['Lamp'])
        self.assertEqual(self.names(tags__name__icontains='light'), ['Lamp'])

    def test_the_number_of_queries_does_not_depend_on_the_number_of_products(self):
        def add(name):
            product = self.product(name, category=Category.objects.create(name=f'Category of {name}'))
            product.tags.add('a', 'b')
            product.attributes.create(attribute=Attribute.objects.get_or_create(name='Color')[0], value=name)
            self.order(product)
            Review.objects.create(product=product, user=self.buyer, rating=4)

        add('One')
        with self.assertNumQueries(6):
            self.client.get(self.list_url)
        for name in ('Two', 'Three', 'Four'):
            add(name)
        with self.assertNumQueries(6):
            self.assertEqual(len(self.names()), 4)

    def test_tags_and_attributes_can_be_replaced(self):
        self.client.force_authenticate(self.seller)
        data = {
            'name': 'Lamp',
            'description': 'Bright',
            'price': '5.00',
            'stock': 1,
            'category': 'home',
            'tags': ['light', 'new'],
            'attributes_data': [{'attribute_name': 'Color', 'value': 'red'}],
        }
        created = self.client.post(self.list_url, data, format='json').data
        self.assertCountEqual(created['tags'], ['light', 'new'])
        self.assertEqual(created['attributes'][0]['value'], 'red')
        self.assertEqual(created['rating'], {'average': 0.0, 'count': 0})

        change = {'tags': ['old'], 'attributes_data': [{'attribute_name': 'Color', 'value': 'blue'}]}
        changed = self.client.patch(created['detail_url'], change, format='json').data
        self.assertEqual(changed['tags'], ['old'])
        self.assertEqual([item['value'] for item in changed['attributes']], ['blue'])

        change = {'attributes_data': [{'attribute_name': 'Color', 'value': 1}, {'attribute_name': 'Color', 'value': 2}]}
        self.assertEqual(self.client.patch(created['detail_url'], change, format='json').status_code, 400)

    def test_long_names_get_a_valid_slug(self):
        first, second = self.product('x' * 100), self.product('x' * 100)
        self.assertLessEqual(max(len(first.slug), len(second.slug)), 100)
        self.assertNotEqual(first.slug, second.slug)


class CategoryNameTest(CatalogueTestCase):
    def test_names_have_to_be_different(self):
        self.client.force_authenticate(User.objects.create_superuser('root@example.com', 'pw', username='root'))
        garden = Category.objects.create(name='Garden')
        url = reverse('api-v1:category-list')
        for name in ('Home', 'home!', '!!!'):
            self.assertEqual(self.client.post(url, {'name': name}).status_code, 400)
        self.assertEqual(self.client.patch(garden.get_absolute_url(), {'name': 'Home'}).status_code, 400)
        self.assertEqual(self.client.patch(garden.get_absolute_url(), {'name': 'Garden'}).status_code, 200)


class ReviewTest(CatalogueTestCase):
    def setUp(self):
        super().setUp()
        self.lamp = self.product('Lamp')
        self.url = reverse('api-v1:product-reviews-list', args=[self.lamp.slug])
        self.client.force_authenticate(self.buyer)

    def test_everybody_who_paid_can_review(self):
        order = self.order(self.lamp)
        for status, allowed in (
            (Order.Status.PENDING, False),
            (Order.Status.CANCELED, False),
            (Order.Status.PAID, True),
            (Order.Status.PROCESSING, True),
            (Order.Status.SHIPPED, True),
            (Order.Status.DELIVERED, True),
        ):
            Review.objects.all().delete()
            Order.objects.filter(pk=order.pk).update(status=status)
            response = self.client.post(self.url, {'rating': 4})
            self.assertEqual(response.status_code, 201 if allowed else 403, status)

    def test_a_second_review_is_refused(self):
        self.order(self.lamp)
        self.client.post(self.url, {'rating': 4})
        self.assertEqual(self.client.post(self.url, {'rating': 5}).status_code, 400)

    @override_settings(CACHES=LOCAL_CACHE)
    def test_the_rating_follows_the_reviews(self):
        def rating():
            return self.client.get(self.lamp.get_absolute_url()).data['rating']

        other = User.objects.create_user('other@example.com', 'pw', username='other')
        self.order(self.lamp, user=other)
        Review.objects.create(product=self.lamp, user=other, rating=5)
        order = self.order(self.lamp)
        review = self.client.post(self.url, {'rating': 2}).data
        self.assertEqual(rating(), {'average': 3.5, 'count': 2})
        order.delete()
        self.assertEqual(self.client.patch(f'{self.url}{review["id"]}/', {'rating': 4}).status_code, 200)
        self.assertEqual(rating(), {'average': 4.5, 'count': 2})
        self.client.delete(f'{self.url}{review["id"]}/')
        self.assertEqual(rating(), {'average': 5.0, 'count': 1})


class RecommenderTest(CatalogueTestCase):
    def test_products_bought_together_come_first(self):
        lamp, bulb, cable, sold_out, vase = (self.product(name) for name in ('Lamp', 'Bulb', 'Cable', 'Old', 'A vase'))
        Product.objects.filter(pk=sold_out.pk).update(stock=0)
        self.order(lamp, cable, sold_out)
        self.order(lamp, cable, bulb)
        self.order(lamp, vase, status=Order.Status.CANCELED)

        self.assertEqual(Recommender().suggest_products_for([lamp]), [cable, bulb])
        self.assertEqual(Recommender().suggest_products_for([lamp, bulb]), [cable])
        self.assertEqual(Recommender().suggest_products_for([]), [])
        shown = self.client.get(lamp.get_absolute_url()).data['recommended_products']
        self.assertEqual([product['name'] for product in shown], ['Cable', 'Bulb', 'A vase'])
