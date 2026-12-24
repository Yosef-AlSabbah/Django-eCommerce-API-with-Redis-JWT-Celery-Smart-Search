"""Settings for development. Never use them on a server that others can reach."""

from importlib.util import find_spec

from .base import *

DEBUG = True

CORS_ALLOWED_ORIGINS = env.list(
    'CORS_ALLOWED_ORIGINS',
    default=[
        'http://localhost:3000',
        'http://127.0.0.1:3000',
        'http://localhost:5173',
        'http://127.0.0.1:5173',
    ],
)

# Without a key, print text messages instead of sending them.
if not SMS_IR_API_KEY:
    SMS_PROVIDER = env('SMS_PROVIDER', default='sms.providers.ConsoleSmsProvider')

# Development tools are used only when requirements-dev.txt is installed.
if find_spec('debug_toolbar'):
    INSTALLED_APPS += ['debug_toolbar']
    MIDDLEWARE.insert(2, 'debug_toolbar.middleware.DebugToolbarMiddleware')
if find_spec('django_extensions'):
    INSTALLED_APPS += ['django_extensions']
