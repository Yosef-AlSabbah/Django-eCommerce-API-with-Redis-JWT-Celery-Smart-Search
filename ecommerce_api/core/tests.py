import json
from unittest.mock import patch

from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from rest_framework_simplejwt.tokens import AccessToken

from ecommerce_api.asgi import application
from shop.models import Category, Product


class WebSocketTest(TransactionTestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('one@example.com', 'pw', username='one')
        category = Category.objects.create(name='Home', slug='home')
        self.product = Product.objects.create(name='Lamp', price=5, stock=1, user=self.user, category=category)
        self.chat = f'/ws/chat/room/{self.product.product_id}/'
        self.token = str(AccessToken.for_user(self.user))

    async def connect(self, path, headers=(), subprotocols=None):
        socket = WebsocketCommunicator(application, path, headers=list(headers), subprotocols=subprotocols)
        connected, answer = await socket.connect()
        if connected:
            await socket.disconnect()
        return connected, answer

    async def test_an_access_token_opens_the_chat(self):
        self.assertEqual(await self.connect(self.chat, subprotocols=['bearer', self.token]), (True, 'bearer'))
        header = (b'authorization', b'Bearer ' + self.token.encode())
        self.assertEqual(await self.connect(self.chat, headers=[header]), (True, None))

    async def test_without_a_valid_token_the_chat_stays_closed(self):
        self.assertFalse((await self.connect(self.chat))[0])
        self.assertFalse((await self.connect(self.chat, subprotocols=['bearer', 'nonsense']))[0])
        await database_sync_to_async(get_user_model().objects.update)(is_active=False)
        self.assertFalse((await self.connect(self.chat, subprotocols=['bearer', self.token]))[0])

    async def test_other_sites_cannot_connect(self):
        with self.settings(ALLOWED_HOSTS=['testserver']):
            for origin, allowed in (
                (b'http://testserver', True),
                (b'http://elsewhere.example', False),
                (b'null', False),
            ):
                connected, _ = await self.connect('/ws/search/', headers=[(b'origin', origin)])
                self.assertEqual(connected, allowed, origin)

    async def test_search_suggestions(self):
        socket = WebsocketCommunicator(application, '/ws/search/')
        await socket.connect()
        await socket.send_to(text_data=json.dumps({'query': 'lam'}))
        self.assertEqual(await socket.receive_json_from(), {'results': ['Lamp']})
        await socket.send_to(text_data=json.dumps({'query': 'lamp'}))
        self.assertEqual(await socket.receive_json_from(), {'error': 'Too many requests'})
        await socket.disconnect()

    async def test_malformed_search_requests_get_an_answer(self):
        for text in ('not json', '[]', '{}', '{"query": 5}'):
            socket = WebsocketCommunicator(application, '/ws/search/')
            await socket.connect()
            await socket.send_to(text_data=text)
            self.assertIn('error', await socket.receive_json_from())
            await socket.disconnect()


class ReadinessTest(TestCase):
    @patch('ecommerce_api.core.health.check_redis')
    def test_it_names_what_is_missing(self, check_redis):
        response = self.client.get('/health/ready/')
        self.assertEqual((response.status_code, response.json()['status']), (200, 'ok'))
        check_redis.side_effect = ConnectionError('secret-host refused')
        with self.assertLogs('ecommerce_api.core.health', 'ERROR'):
            response = self.client.get('/health/ready/')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['checks'], {'database': 'ok', 'redis': 'unavailable'})
        self.assertNotContains(response, 'secret-host', status_code=503)


class LivenessTest(SimpleTestCase):
    def test_it_needs_no_service_and_no_allowed_host(self):
        self.assertEqual(self.client.get('/health/live/', HTTP_HOST='10.0.0.1').status_code, 200)
