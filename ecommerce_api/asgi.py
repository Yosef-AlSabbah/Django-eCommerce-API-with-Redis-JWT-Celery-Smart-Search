"""
ASGI config for ecommerce_api project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.0/howto/deployment/asgi/
"""

import os

from channels.routing import ProtocolTypeRouter, URLRouter
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ecommerce_api.settings')

django_asgi_application = get_asgi_application()

# Import these after Django is initialized
from chat.routing import websocket_urlpatterns as chat_ws  # noqa: E402
from ecommerce_api.core.websockets import websocket_middleware  # noqa: E402
from shop.routing import websocket_urlpatterns as search_ws  # noqa: E402

websocket_urlpatterns = chat_ws + search_ws

application = ProtocolTypeRouter(
    {
        'http': django_asgi_application,
        'websocket': websocket_middleware(
            URLRouter(
                websocket_urlpatterns,
            )
        ),
    }
)
