"""Sign-in, limits, tokens and rights."""

import re

from django.contrib.admin.sites import site
from django.contrib.auth.models import Permission
from django.core import mail
from django.test import RequestFactory, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from account.models import UserAccount
from chat.models import Message
from shop.models import Category, Product

PASSWORD = 'S@mpleP@ss123'
LOCAL_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'access'}}


class AccessTestCase(APITestCase):
    def setUp(self):
        self.user = UserAccount.objects.create_user('one@example.com', PASSWORD, username='one')
        self.me = reverse('auth:current_user')

    def sign_in(self, user):
        token = RefreshToken.for_user(user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')
        return token


class RegistrationTest(AccessTestCase):
    def test_the_link_in_the_activation_email_works(self):
        data = {'email': 'new@example.com', 'username': 'new', 'password': PASSWORD, 're_password': PASSWORD}
        with self.settings(DOMAIN='shop.example.com'):
            self.client.post(reverse('auth:register'), data)
        uid, token = re.search(r'http://shop\.example\.com/activate/([^/]+)/([^/]+)/', mail.outbox[0].body).groups()

        self.assertContains(self.client.get(f'/activate/{uid}/{token}/'), uid)
        response = self.client.post(reverse('auth:activate'), {'uid': uid, 'token': token})

        self.assertLess(response.status_code, 300)
        self.assertTrue(UserAccount.objects.get(username='new').is_active)
        self.assertIn('activated', mail.outbox[1].subject)

    def test_two_people_can_register_with_an_empty_phone_number(self):
        for name in ('a-user', 'b-user'):
            data = {
                'email': f'{name}@example.com',
                'username': name,
                'phone_number': '',
                'password': PASSWORD,
                're_password': PASSWORD,
            }
            self.assertEqual(self.client.post(reverse('auth:register'), data).status_code, 201)


class ProfileTest(AccessTestCase):
    def test_a_weak_password_is_refused(self):
        self.sign_in(self.user)
        response = self.client.patch(self.me, {'password': '123'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('password', response.data['errors'])

    def test_a_phone_number_belongs_to_one_account(self):
        UserAccount.objects.create_user('two@example.com', PASSWORD, username='two', phone_number='+970599000001')
        self.sign_in(self.user)
        self.assertEqual(self.client.patch(self.me, {'phone_number': '+970599000001'}).status_code, 400)
        self.assertEqual(self.client.patch(self.me, {'phone_number': '+970599000002'}).status_code, 200)
        self.assertEqual(self.client.patch(self.me, {'phone_number': ''}).status_code, 200)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.phone_number)

    def test_a_seller_with_chat_messages_can_delete_the_account(self):
        product = Product.objects.create(
            name='Lamp', price=5, stock=1, user=self.user, category=Category.objects.create(name='Home', slug='home')
        )
        buyer = UserAccount.objects.create_user('two@example.com', PASSWORD, username='two')
        Message.objects.create(sender=buyer, recipient=self.user, product=product, content='Hello')
        self.sign_in(self.user)
        response = self.client.delete(self.me)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b'')
        self.assertFalse(UserAccount.objects.filter(username='one').exists())


class ChangePasswordTest(AccessTestCase):
    new = 'An0ther-Pass'

    def change(self, **data):
        response = self.client.patch(self.me, data)
        self.user.refresh_from_db()
        return response

    def test_the_current_password_is_needed(self):
        self.sign_in(self.user)
        for data in ({}, {'current_password': 'wrong'}, {'current_password': self.new}):
            response = self.change(password=self.new, first_name='X', **data)
            self.assertEqual(response.status_code, 400)
            self.assertIn('current_password', response.data['errors'])
            self.assertTrue(self.user.check_password(PASSWORD))
            self.assertNotEqual(self.user.first_name, 'X')
        response = self.change(password=self.new, current_password=PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('password', response.content.decode().replace('An0ther', ''))
        self.assertTrue(self.user.check_password(self.new))

    def test_other_changes_do_not_need_it(self):
        self.sign_in(self.user)
        self.assertEqual(self.change(first_name='X').status_code, 200)
        # PUT always contains a password. The one that is already set counts as proof.
        self.assertEqual(self.client.put(self.me, {'first_name': 'Y', 'password': PASSWORD}).status_code, 200)

    def test_an_account_without_a_password_can_get_one(self):
        self.user.set_unusable_password()
        self.user.save()
        self.sign_in(self.user)
        self.assertEqual(self.change(password=self.new).status_code, 200)
        self.assertTrue(self.user.check_password(self.new))


class TokenTest(AccessTestCase):
    def test_a_new_password_ends_all_sessions(self):
        refresh = self.sign_in(self.user)
        self.assertEqual(self.client.get(self.me).status_code, 200)

        self.client.patch(self.me, {'password': 'An0ther-Pass', 'current_password': PASSWORD})

        self.assertEqual(self.client.get(self.me).status_code, 401)
        self.client.credentials()
        renewed = self.client.post(reverse('auth:jwt-refresh'), {'refresh': str(refresh)})
        if renewed.status_code == 200:
            self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {renewed.data["data"]["access"]}')
            self.assertEqual(self.client.get(self.me).status_code, 401)

    def test_a_refused_request_says_how_to_sign_in(self):
        self.assertIn('Bearer', self.client.get(self.me).headers['WWW-Authenticate'])


@override_settings(CACHES=LOCAL_CACHE)
class ThrottleTest(AccessTestCase):
    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)

    def attempt(self, **headers):
        data = {'email': self.user.email, 'password': 'wrong'}
        return self.client.post(reverse('auth:jwt-create'), data, **headers)

    def test_attempts_to_sign_in_are_limited(self):
        for _ in range(10):
            self.assertEqual(self.attempt().status_code, 401)
        response = self.attempt()
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response.headers['Retry-After']), 0)

    def test_a_forged_address_does_not_help(self):
        statuses = {self.attempt(HTTP_X_FORWARDED_FOR=f'10.0.0.{n}').status_code for n in range(11)}
        self.assertIn(429, statuses)


class CartSessionTest(APITestCase):
    def test_the_session_key_is_only_in_the_cookie(self):
        response = self.client.get('/api/v1/cart/')
        self.assertIn('sessionid', response.cookies)
        self.assertNotIn('X-Session-ID', response.headers)


class UserAdminTest(AccessTestCase):
    def request_by(self, user):
        request = RequestFactory().get('/')
        request.user = user
        return request

    def test_staff_cannot_promote_themselves(self):
        self.user.is_staff = True
        self.user.save()
        admin = site.get_model_admin(UserAccount)
        root = UserAccount.objects.create_superuser('root@example.com', PASSWORD, username='root')
        self.assertFalse(admin.has_change_permission(self.request_by(self.user)))

        self.user.user_permissions.add(Permission.objects.get(codename='change_useraccount'))
        user = UserAccount.objects.get(pk=self.user.pk)
        request = self.request_by(user)

        self.assertTrue(admin.has_change_permission(request, user))
        self.assertFalse(admin.has_change_permission(request, root))
        self.assertLessEqual(
            {'is_superuser', 'groups', 'user_permissions'}, {*admin.get_readonly_fields(request, user)}
        )
        self.assertNotIn('groups', admin.get_readonly_fields(self.request_by(root), user))

        self.client.force_login(root)
        self.assertEqual(self.client.get(f'/admin/account/useraccount/{user.pk}/change/').status_code, 200)
        self.client.force_login(user)
        self.assertEqual(self.client.get(f'/admin/account/useraccount/{user.pk}/change/').status_code, 200)
