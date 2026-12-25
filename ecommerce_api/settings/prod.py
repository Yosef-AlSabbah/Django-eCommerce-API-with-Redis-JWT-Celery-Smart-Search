"""Settings for production. Everything that differs between deployments comes from the environment."""

from django.core.exceptions import ImproperlyConfigured

from .base import *

DEBUG = False

if SECRET_KEY.startswith('django-insecure'):
    raise ImproperlyConfigured('Set SECRET_KEY to a long random value before running with DEBUG=False.')

if PAYMENT_GATEWAY not in PAYMENT_GATEWAYS or SHIPPING_PROVIDER not in SHIPPING_PROVIDERS:
    raise ImproperlyConfigured('PAYMENT_GATEWAY or SHIPPING_PROVIDER is unknown, or only meant for development.')

# Comma-separated "Name <address>" entries that receive error reports.
if SMS_PROVIDER == 'sms.providers.ConsoleSmsProvider':
    raise ImproperlyConfigured('ConsoleSmsProvider writes one-time codes to the log. It is only meant for development.')

ADMINS = [parts for parts in getaddresses(env.list('ADMINS', default=[])) if parts[1]]

# Turn this off only when the site is really served over plain HTTP, for example on a local machine.
USE_HTTPS = env.bool('USE_HTTPS', default=True)

SECURE_SSL_REDIRECT = USE_HTTPS
SESSION_COOKIE_SECURE = USE_HTTPS
CSRF_COOKIE_SECURE = USE_HTTPS
SECURE_HSTS_SECONDS = env.int('SECURE_HSTS_SECONDS', default=3600 if USE_HTTPS else 0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool('SECURE_HSTS_INCLUDE_SUBDOMAINS', default=False)
SECURE_HSTS_PRELOAD = env.bool('SECURE_HSTS_PRELOAD', default=False)

# Trust X-Forwarded-Proto only behind a proxy that always sets it, like the bundled nginx.
if env.bool('BEHIND_PROXY', default=False):
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
