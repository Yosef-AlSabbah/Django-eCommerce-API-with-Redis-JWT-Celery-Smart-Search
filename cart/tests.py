from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase, APIClient

from shop.models import Product, Category

User = get_user_model()


class CartTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='testpassword'
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.category = Category.objects.create(name='Test Category')
        self.product = Product.objects.create(
            name='Test Product',
            category=self.category,
            price=10.00,
            stock=10,
            user=self.user
        )

    def test_add_to_cart(self):
        url = reverse('api-v1:cart-add', kwargs={'product_id': self.product.product_id})
        data = {'quantity': 2}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.session['cart'][str(self.product.product_id)]['quantity'], 2)

    def test_remove_from_cart(self):
        # Add to cart first
        url = reverse('api-v1:cart-add', kwargs={'product_id': self.product.product_id})
        data = {'quantity': 2}
        self.client.post(url, data)

        # Then remove
        url = reverse('api-v1:cart-remove', kwargs={'product_id': self.product.product_id})
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn(str(self.product.product_id), self.client.session['cart'])

    def test_clear_cart(self):
        # Add to cart first
        url = reverse('api-v1:cart-add', kwargs={'product_id': self.product.product_id})
        data = {'quantity': 2}
        self.client.post(url, data)

        # Then clear
        url = reverse('api-v1:cart-clear')
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertNotIn('cart', self.client.session)

    def test_list_cart(self):
        self.client.post(reverse('api-v1:cart-add', kwargs={'product_id': self.product.product_id}), {'quantity': 2})
        for _ in range(2):  # Reading the cart must not change what is stored in the session.
            response = self.client.get(reverse('api-v1:cart-list'))
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(response.data['items'][0]['quantity'], 2)
            self.assertEqual(response.data['total_price']['with_discount'], 20)

    def test_clear_cart_twice(self):
        for _ in range(2):
            response = self.client.delete(reverse('api-v1:cart-clear'))
            self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_products_that_were_deleted_are_ignored(self):
        self.client.post(reverse('api-v1:cart-add', kwargs={'product_id': self.product.product_id}), {'quantity': 2})
        self.product.delete()
        response = self.client.get(reverse('api-v1:cart-list'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['items'], [])
