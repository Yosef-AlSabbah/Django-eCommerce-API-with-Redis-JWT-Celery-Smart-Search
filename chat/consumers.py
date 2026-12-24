import json
from logging import getLogger

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.contrib.auth import get_user_model
from django.db.models import Q

from .models import Message

logger = getLogger(__name__)

MAX_MESSAGE_LENGTH = 1000


class ChatConsumer(AsyncWebsocketConsumer):
    """
    Private chat between the seller of a product and the people interested in it.

    Every connection joins one group that belongs to a single user and product. A message is delivered
    to the group of its sender and the group of its recipient, and to nobody else. A seller therefore
    receives the messages of all their buyers on one connection, while buyers never see each other.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = None
        self.product = None
        self.product_id = None
        self.room_group_name = None

    async def connect(self):
        """Accept the connection if the user is authenticated and the product exists."""
        self.user = self.scope['user']
        if not self.user.is_authenticated:
            await self.close()
            return

        self.product_id = self.scope['url_route']['kwargs']['product_id']
        self.product = await self.get_product(self.product_id)
        if self.product is None:
            await self.close()
            return

        self.room_group_name = self.group_name_for(self.user.pk)
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept(subprotocol=self.scope.get('accepted_subprotocol'))

    async def disconnect(self, close_code):
        """Leave the group. Nothing was joined if the connection was refused."""
        if self.room_group_name:
            await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        """
        Validate, store and then deliver a message.

        Expects a JSON object with:
            - message: the text of the message
            - recipient: username of the buyer, required only when the seller is writing
        """
        try:
            payload = json.loads(text_data)
        except (json.JSONDecodeError, TypeError):
            await self.send_error('Invalid JSON format')
            return
        if not isinstance(payload, dict):
            await self.send_error('Invalid JSON format')
            return

        content = payload.get('message', '')
        content = content.strip() if isinstance(content, str) else ''
        if not content:
            await self.send_error('Message content is required')
            return
        if len(content) > MAX_MESSAGE_LENGTH:
            await self.send_error(f'Message too long. Maximum {MAX_MESSAGE_LENGTH} characters allowed.')
            return

        if self.user.pk == self.product.user_id:
            username = payload.get('recipient')
            if not username or not isinstance(username, str):
                await self.send_error('Recipient username is required when seller sends message')
                return
            recipient = await self.get_buyer(username)
            if recipient is None:
                # The same answer for unknown users and for users who are not part of a conversation.
                await self.send_error('Recipient user not found')
                return
        else:
            recipient = self.product.user

        # Store first, so that nobody receives a message that was never saved.
        try:
            message = await Message.objects.acreate(
                sender=self.user,
                recipient=recipient,
                product=self.product,
                content=content,
            )
        except Exception:
            logger.exception('Could not save a chat message for product %s', self.product_id)
            await self.send_error('Failed to save message. Please try again.')
            return

        await self.send(
            text_data=json.dumps(
                {
                    'type': 'message_sent',
                    'message_id': message.id,
                    'timestamp': message.sent_at.isoformat(),
                }
            )
        )

        event = {
            'type': 'chat_message',
            'message': content,
            'sender': self.user.username,
            'recipient': recipient.username,
            'datetime': message.sent_at.isoformat(),
            'message_id': message.id,
        }
        for user_id in (self.user.pk, recipient.pk):
            await self.channel_layer.group_send(self.group_name_for(user_id), event)

    async def chat_message(self, event):
        """Forward a delivered message to the WebSocket."""
        await self.send(
            text_data=json.dumps(
                {
                    'message': event['message'],
                    'sender': event['sender'],
                    'recipient': event['recipient'],
                    'datetime': event['datetime'],
                    'message_id': event['message_id'],
                }
            )
        )

    async def send_error(self, error):
        await self.send(text_data=json.dumps({'error': error}))

    def group_name_for(self, user_id):
        # The primary key, not the id from the URL: the URL accepts the same UUID in different spellings.
        return f'chat_product_{self.product.pk}_user_{user_id}'

    @database_sync_to_async
    def get_product(self, product_id):
        from django.core.exceptions import ValidationError

        from shop.models import Product

        try:
            return Product.objects.select_related('user').get(product_id=product_id)
        except (Product.DoesNotExist, ValidationError):
            return None

    @database_sync_to_async
    def get_buyer(self, username):
        """
        Return the user a seller may write to: someone who already wrote to the seller about this
        product, or who ordered it.
        """
        return (
            get_user_model()
            .objects.filter(username=username)
            .filter(
                Q(sent_chat_messages__product=self.product, sent_chat_messages__recipient=self.user)
                | Q(orders__items__product=self.product)
            )
            .exclude(pk=self.user.pk)
            .distinct()
            .first()
        )
