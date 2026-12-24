import logging

import redis
from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

logger = logging.getLogger(__name__)


def check_database():
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')


def check_redis():
    # Not through the cache, whose backend may be configured to hide errors.
    client = redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
    try:
        client.ping()
    finally:
        client.close()


@never_cache
@require_safe
def readiness(request):
    """
    Whether this process can do its work: 200, or 503 with the parts that are not available.
    The reasons are only written to the log. `/health/live/` does not look at other services.
    """
    checks = {}
    for name, check in (('database', check_database), ('redis', check_redis)):
        try:
            check()
            checks[name] = 'ok'
        except Exception:
            logger.exception('Readiness check failed: %s', name)
            checks[name] = 'unavailable'
    ready = set(checks.values()) == {'ok'}
    return JsonResponse({'status': 'ok' if ready else 'unavailable', 'checks': checks}, status=200 if ready else 503)
