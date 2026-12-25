from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import OTPCode
from .providers import ConsoleSmsProvider

User = get_user_model()


class OTPCodeModelTest(TestCase):
    def test_is_expired(self):
        # Create an expired OTP
        expired_otp = OTPCode.objects.create(
            phone="1234567890", code="123456", expires_at=timezone.now() - timedelta(minutes=1)
        )
        self.assertTrue(expired_otp.is_expired())

        # Create a non-expired OTP
        non_expired_otp = OTPCode.objects.create(
            phone="1234567890", code="654321", expires_at=timezone.now() + timedelta(minutes=1)
        )
        self.assertFalse(non_expired_otp.is_expired())


class RequestOTPTest(APITestCase):
    @patch('sms.providers.SmsIrProvider.send_otp')
    def test_request_otp_success(self, mock_send_otp):
        mock_send_otp.return_value = {'status': 1}
        url = reverse('sms:request-otp')
        data = {'phone': '1234567890'}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['message'], 'OTP sent successfully')
        self.assertTrue(response.data['success'])
        self.assertTrue(OTPCode.objects.filter(phone='1234567890').exists())

    def test_request_otp_no_phone(self):
        url = reverse('sms:request-otp')
        data = {}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['message'], 'Phone number is required')
        self.assertFalse(response.data['success'])


class VerifyOTPTest(APITestCase):
    def setUp(self):
        self.phone = '1234567890'
        self.code = '123456'
        self.otp = OTPCode.objects.create(
            phone=self.phone, code=self.code, expires_at=timezone.now() + timedelta(minutes=5)
        )
        self.url = reverse('sms:verify-otp')

    def test_verify_otp_success(self):
        data = {'phone': self.phone, 'code': self.code}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['message'], 'OTP verified successfully')
        self.assertTrue(response.data['success'])
        self.assertIn('access', response.data['data'])
        self.assertIn('refresh', response.data['data'])
        self.otp.refresh_from_db()
        self.assertTrue(self.otp.used)

    def test_verify_otp_invalid_code(self):
        data = {'phone': self.phone, 'code': '654321'}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['message'], 'Invalid or expired OTP')
        self.assertFalse(response.data['success'])

    def test_verify_otp_expired_code(self):
        self.otp.expires_at = timezone.now() - timedelta(minutes=1)
        self.otp.save()
        data = {'phone': self.phone, 'code': self.code}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['message'], 'Invalid or expired OTP')
        self.assertFalse(response.data['success'])


@patch('sms.providers.SmsIrProvider.send_otp', return_value={'status': 1})
class OneTimeCodeTest(APITestCase):
    phone = '+970599123456'

    def request(self, phone=None):
        return self.client.post(reverse('auth:request-otp'), {'phone': phone or self.phone})

    def verify(self, code, namespace='auth'):
        return self.client.post(reverse(f'{namespace}:verify-otp'), {'phone': self.phone, 'code': code})

    def age_codes(self, **age):
        OTPCode.objects.update(created_at=timezone.now() - timedelta(**age))

    def test_new_numbers_get_an_account(self, send_otp):
        for phone in (self.phone, '+970599123457'):
            self.assertEqual(self.request(phone).status_code, 200)
            code = send_otp.call_args.args[1]
            response = self.client.post(reverse('auth:verify-otp'), {'phone': phone, 'code': code})
            self.assertEqual(response.status_code, 200)
            self.assertIn('access', response.data)
            user = User.objects.get(phone_number=phone)
            self.assertFalse(user.has_real_email)
            self.assertFalse(user.has_usable_password())
            self.assertNotIn(phone.strip('+'), user.username)

    def test_an_existing_account_is_used(self, send_otp):
        user = User.objects.create_user(
            'a@example.com', 'pw', username='a', phone_number=self.phone, phone_verified=True
        )
        self.request()
        self.assertEqual(self.verify(send_otp.call_args.args[1], 'sms').status_code, 200)
        self.assertEqual(User.objects.get(), user)

    def test_an_inactive_account_gets_no_tokens(self, send_otp):
        User.objects.create_user(
            'a@example.com', 'pw', username='a', phone_number=self.phone, phone_verified=True, is_active=False
        )
        self.request()
        self.assertEqual(self.verify(send_otp.call_args.args[1]).status_code, 400)

    def test_a_number_that_was_never_confirmed_does_not_sign_in_to_that_account(self, send_otp):
        other = User.objects.create_user('a@example.com', 'pw', username='a', phone_number=self.phone, is_active=False)
        self.request()
        self.assertEqual(self.verify(send_otp.call_args.args[1]).status_code, 200)
        other.refresh_from_db()
        self.assertIsNone(other.phone_number)
        self.assertTrue(User.objects.get(phone_number=self.phone).phone_verified)

    def test_confirm_a_number(self, send_otp):
        url = reverse('auth:confirm-phone')
        user = User.objects.create_user('a@example.com', 'pw', username='a')
        other = User.objects.create_user('b@example.com', 'pw', username='b', phone_number=self.phone)
        self.assertEqual(self.client.post(url, {'phone': self.phone, 'code': '1'}).status_code, 401)
        self.client.force_authenticate(user)
        self.assertEqual(self.client.post(url, {'phone': self.phone}).status_code, 400)
        self.request()
        data = {'phone': self.phone, 'code': send_otp.call_args.args[1]}
        self.assertEqual(self.client.post(url, {**data, 'code': '000000'}).status_code, 400)
        self.assertEqual(OTPCode.objects.get().attempts, 1)
        self.assertEqual(self.client.post(url, data).status_code, 200)
        user.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((user.phone_number, user.phone_verified, other.phone_number), (self.phone, True, None))

        # The number of a confirmed account cannot be taken over, and a changed number has to be confirmed again.
        self.client.force_authenticate(other)
        OTPCode.objects.create(phone=self.phone, code='123456', expires_at=timezone.now() + timedelta(minutes=1))
        self.assertEqual(self.client.post(url, {'phone': self.phone, 'code': '123456'}).status_code, 400)
        self.client.force_authenticate(user)
        me = reverse('auth:current_user')
        self.assertTrue(self.client.patch(me, {'phone_number': self.phone}).json()['data']['data']['phone_verified'])
        self.assertFalse(
            self.client.patch(me, {'phone_number': '+970599000000'}).json()['data']['data']['phone_verified']
        )

    def test_spellings_of_a_number_share_the_limits(self, send_otp):
        self.assertEqual(self.request('+970599123456').status_code, 200)
        self.assertEqual(self.request('0599123456').status_code, 429)
        self.assertEqual(self.request('+97059912345\u0666').status_code, 400)
        with patch('sms.services.cache.add', return_value=False):
            self.assertEqual(self.request('+970599000000').status_code, 429)

    def test_codes_per_day_are_limited(self, send_otp):
        self.request()
        code = OTPCode.objects.get()
        OTPCode.objects.bulk_create(OTPCode(phone=code.phone, code='1', expires_at=code.expires_at) for _ in range(9))
        self.age_codes(hours=2)
        self.assertEqual(self.request().status_code, 429)

    def test_a_code_works_once(self, send_otp):
        self.request()
        code = send_otp.call_args.args[1]
        self.assertEqual(self.verify(code).status_code, 200)
        self.assertEqual(self.verify(code).status_code, 400)

    def test_wrong_guesses_are_limited(self, send_otp):
        self.request()
        for _ in range(5):
            self.assertEqual(self.verify('000000').json()['message'], 'Invalid OTP')
        self.assertEqual(self.verify(send_otp.call_args.args[1]).status_code, 400)

    def test_a_new_code_replaces_the_old_one(self, send_otp):
        self.request()
        old = send_otp.call_args.args[1]
        self.age_codes(minutes=2)
        self.request()
        new = send_otp.call_args.args[1]
        if old != new:
            self.assertEqual(self.verify(old).status_code, 400)
        self.assertEqual(self.verify(new).status_code, 200)

    def test_codes_cannot_be_requested_too_often(self, send_otp):
        self.assertEqual(self.request().status_code, 200)
        response = self.request()
        self.assertEqual(response.status_code, 429)
        self.assertIn('Retry-After', response.headers)
        for _ in range(4):
            self.age_codes(minutes=2)
            self.assertEqual(self.request().status_code, 200)
        self.age_codes(minutes=2)
        self.assertEqual(self.request().status_code, 429)
        self.assertEqual(send_otp.call_count, 5)

    def test_an_invalid_number_is_refused(self, send_otp):
        for phone in ('abc', '123', '+9705991234567890123'):
            self.assertEqual(self.request(phone).status_code, 400)
        send_otp.assert_not_called()

    def test_a_failure_of_the_provider_does_not_block_the_next_try(self, send_otp):
        send_otp.return_value = {'error': 'down'}
        self.assertEqual(self.request().status_code, 500)
        send_otp.return_value = {'status': 1}
        self.assertEqual(self.request().status_code, 200)


class ConsoleSmsProviderTest(TestCase):
    def test_it_prints_the_code(self):
        with patch('builtins.print') as output:
            self.assertEqual(ConsoleSmsProvider().send_otp('+970599123456', '123456', 1), {'status': 1})
        self.assertIn('123456', output.call_args.args[0])
