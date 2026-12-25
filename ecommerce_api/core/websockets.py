from channels.auth import AuthMiddlewareStack
from channels.db import database_sync_to_async
from channels.security.websocket import OriginValidator
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from rest_framework.exceptions import APIException
from rest_framework_simplejwt.authentication import JWTAuthentication


class BrowserOriginValidator(OriginValidator):
    """
    Refuse browsers that open a connection from an unknown site.

    Browsers always send an Origin header and add the session cookie by themselves. Other clients,
    such as mobile apps, send none and have to authenticate on purpose, so they are let through.
    """

    def valid_origin(self, parsed_origin):
        return parsed_origin is None or self.validate_origin(parsed_origin)


class JWTAuthMiddleware:
    """
    Authenticate a WebSocket with an access token, next to the session cookie.

    Clients that can set headers send `Authorization: Bearer <token>`. Browsers cannot, so they pass
    the token as a subprotocol: `new WebSocket(url, ['bearer', token])`. It does not belong in the
    URL, because URLs are written to logs.
    """

    def __init__(self, application):
        self.application = application

    async def __call__(self, scope, receive, send):
        scope = dict(scope)
        token = None
        subprotocols = scope.get('subprotocols') or []
        if len(subprotocols) == 2 and subprotocols[0] == 'bearer':
            token = subprotocols[1].encode()
            # The consumer has to confirm one of the subprotocols, or browsers close the connection.
            scope['accepted_subprotocol'] = 'bearer'
        else:
            kind, _, value = dict(scope['headers']).get(b'authorization', b'').partition(b' ')
            if kind.lower() == b'bearer':
                token = value.strip()
        if token is not None:
            scope['user'] = await self.get_user(token)
        return await self.application(scope, receive, send)

    @database_sync_to_async
    def get_user(self, token):
        authentication = JWTAuthentication()
        try:
            return authentication.get_user(authentication.get_validated_token(token))
        except APIException:
            return AnonymousUser()


def websocket_middleware(application):
    origins = [*settings.ALLOWED_HOSTS, *settings.CORS_ALLOWED_ORIGINS]
    return BrowserOriginValidator(AuthMiddlewareStack(JWTAuthMiddleware(application)), origins)
