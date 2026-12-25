import os
import subprocess
import sys
from io import StringIO

from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings


class LivenessTest(SimpleTestCase):
    @override_settings(ALLOWED_HOSTS=['shop.example.com'], SECURE_SSL_REDIRECT=True)
    def test_answers_without_https_and_for_any_host(self):
        response = self.client.get('/health/live/', headers={'host': 'localhost:8000'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})


class ApiDescriptionTest(SimpleTestCase):
    def test_it_is_complete(self):
        call_command('spectacular', '--fail-on-warn', '--file', os.devnull)


class PublicPagesTest(TestCase):
    def test_root_schema_and_documentation(self):
        for url in ('/', '/api/schema/', '/api/schema/swagger-ui/', '/api/schema/redoc/', '/sitemap.xml', '/feed/'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)


class SettingsTest(SimpleTestCase):
    """`ecommerce_api.settings` follows DEBUG, and production settings are strict."""

    def read(self, expression, **env):
        env = {
            'PATH': os.environ['PATH'],
            'DATABASE_URL': 'sqlite://:memory:',
            'REDIS_URL': 'redis://localhost:6379/1',
            'CELERY_BROKER_URL': 'memory://',
            'CELERY_RESULT_BACKEND': 'cache+memory://',
            'SECRET_KEY': 'a-long-random-value',
            'DJANGO_SETTINGS_MODULE': 'ecommerce_api.settings',
            'PYTHONDONTWRITEBYTECODE': '1',
            **env,
        }
        return subprocess.run(  # noqa: S603
            [sys.executable, '-c', f'from django.conf import settings; print({expression})'],
            cwd=settings.BASE_DIR,
            env=env,
            capture_output=True,
            text=True,
        )

    def test_debug_selects_the_settings(self):
        expression = 'settings.DEBUG, settings.SESSION_COOKIE_SECURE'
        self.assertEqual(self.read(expression, DEBUG='True').stdout.strip(), 'True False')
        self.assertEqual(self.read(expression, DEBUG='False').stdout.strip(), 'False True')

    def test_production_refuses_the_example_key(self):
        result = self.read('settings.DEBUG', DEBUG='False', SECRET_KEY='django-insecure-example')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Set SECRET_KEY', result.stderr)


class MigrationsTest(TestCase):
    def test_models_and_migrations_agree(self):
        call_command('makemigrations', check=True, dry_run=True, verbosity=0)


class CommandsTest(TestCase):
    def test_demo_data_can_be_created_twice(self):
        from shop.models import Product

        for _ in range(2):
            call_command('populate_shop', no_images=True, stdout=StringIO())
        self.assertGreater(Product.objects.count(), 5)
        self.assertEqual(Product.objects.count(), Product.objects.values('name').distinct().count())

    def test_superuser_needs_a_password_outside_development(self):
        from account.models import UserAccount

        with self.assertRaises(CommandError):
            call_command('create_superuser', password=None)
        call_command('create_superuser', password='a-real-password', stdout=StringIO())
        user = UserAccount.objects.get(email='admin@admin.com')
        self.assertTrue(user.is_superuser and user.is_active and user.check_password('a-real-password'))
