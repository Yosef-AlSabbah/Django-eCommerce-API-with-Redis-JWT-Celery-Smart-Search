"""
Settings for the tests. They work on a clean clone without an `.env` file or any running service.

Set TEST_DATABASE_URL to run the tests on PostgreSQL, which also covers the PostgreSQL-only code:
TEST_DATABASE_URL=postgres://user:password@localhost:5432/db pytest
"""

import os

# These win over an `.env` file, so that tests never touch development services.
os.environ.update(
    {
        'DEBUG': 'False',
        'SECRET_KEY': 'only-for-tests-and-long-enough-for-hs256-signatures',
        'DATABASE_URL': os.environ.get('TEST_DATABASE_URL', 'sqlite://:memory:'),
        'REDIS_URL': os.environ.get('TEST_REDIS_URL', 'redis://localhost:6379/15'),
        'CELERY_BROKER_URL': 'memory://',
        'CELERY_RESULT_BACKEND': 'cache+memory://',
        'EMAIL_URL': 'memorymail://',
        'DOMAIN': 'testserver',
        'SITE_NAME': 'Hypex',
    }
)

from .base import *  # noqa: E402

ALLOWED_HOSTS = ['testserver', 'localhost']

# Do not cache in tests, to avoid side effects between them.
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}}
SESSION_ENGINE = 'django.contrib.sessions.backends.db'

CHANNEL_LAYERS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}

# Run tasks immediately, without a worker.
CELERY_TASK_ALWAYS_EAGER = True

# Hashing is slow on purpose. Tests do not need that.
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

# Not real. conftest.py stops every request to another machine.
ZIBAL_MERCHANT_ID = 'test-merchant'
POSTEX_API_KEY = 'test-key'
SMS_IR_API_KEY = 'test-key'
