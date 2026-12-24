import json
import time

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from shop.models import Product
from shop.utils import search_products

COOLDOWN = 0.5  # seconds between two requests of a connection
MAX_QUERY_LENGTH = 100
MAX_SUGGESTIONS = 5


class SearchConsumer(AsyncWebsocketConsumer):
    """
    Suggest product names while someone is typing.

    Expects `{"query": "..."}` and answers with `{"results": ["name", ...]}` or `{"error": "..."}`.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_request = None

    async def connect(self):
        await self.accept(subprotocol=self.scope.get('accepted_subprotocol'))

    async def receive(self, text_data=None, bytes_data=None):
        now = time.monotonic()
        if self.last_request is not None and now - self.last_request < COOLDOWN:
            await self.reply(error='Too many requests')
            return
        self.last_request = now

        try:
            query = json.loads(text_data)['query']
        except (ValueError, TypeError, KeyError):
            query = None
        if not isinstance(query, str):
            await self.reply(error='Expected a JSON object with a "query"')
            return

        query = query.strip()[:MAX_QUERY_LENGTH]
        await self.reply(results=await self.get_suggestions(query) if query else [])

    async def reply(self, **content):
        await self.send(text_data=json.dumps(content))

    @database_sync_to_async
    def get_suggestions(self, query):
        products = search_products(Product.objects.all(), query)
        return [product.name for product in products[:MAX_SUGGESTIONS]]
