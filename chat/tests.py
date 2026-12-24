import json
from unittest.mock import patch

from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.test import TestCase, TransactionTestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient
from orders.models import Order, OrderItem
from shop.models import Product, Category
from .models import Message
from ecommerce_api.asgi import application

class MessageModelTest(TestCase):
    def setUp(self):
        self.sender = get_user_model().objects.create_user(
            username='sender',
            email='sender@example.com',
            password='password'
        )
        self.recipient = get_user_model().objects.create_user(
            username='recipient',
            email='recipient@example.com',
            password='password'
        )
        self.category = Category.objects.create(name='Test Category')
        self.product = Product.objects.create(
            name='Test Product',
            user=self.recipient,
            category=self.category,
            price=10.00,
            stock=1,
            description='Test Description',
        )

    def test_create_message(self):
        message = Message.objects.create(
            sender=self.sender,
            recipient=self.recipient,
            product=self.product,
            content='This is a test message.'
        )
        self.assertEqual(Message.objects.count(), 1)
        self.assertEqual(message.sender, self.sender)
        self.assertEqual(message.recipient, self.recipient)
        self.assertEqual(message.product, self.product)
        self.assertEqual(message.content, 'This is a test message.')
        self.assertIsNotNone(message.sent_at)


class ProductChatAPIViewTest(TestCase):
    def setUp(self):
        self.user1 = get_user_model().objects.create_user(username='user1', email='user1@test.com', password='password')
        self.user2 = get_user_model().objects.create_user(username='user2', email='user2@test.com', password='password')
        self.category = Category.objects.create(name='Test Category')
        self.product = Product.objects.create(
            name='Test Product',
            user=self.user2,
            category=self.category,
            price=100.0,
            stock=10,
        )
        self.client = APIClient()

        # Create some messages for the product
        for i in range(15):
            Message.objects.create(
                sender=self.user1,
                recipient=self.user2,
                product=self.product,
                content=f'Message {i}'
            )

    def test_get_product_chat_messages_authenticated(self):
        self.client.force_authenticate(user=self.user1)
        url = reverse('api-v1:chat', kwargs={'product_id': self.product.product_id})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['data']['messages']), 10)

    def test_get_product_chat_messages_unauthenticated(self):
        url = reverse('api-v1:chat', kwargs={'product_id': self.product.product_id})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 401)

    def test_get_product_chat_messages_product_not_found(self):
        self.client.force_authenticate(user=self.user1)
        import uuid
        non_existent_uuid = uuid.uuid4()
        url = reverse('api-v1:chat', kwargs={'product_id': non_existent_uuid})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_pagination(self):
        self.client.force_authenticate(user=self.user1)
        url = reverse('api-v1:chat', kwargs={'product_id': self.product.product_id})
        response = self.client.get(url, {'page': 2, 'page_size': 5})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['data']['messages']), 5)

    def test_history_is_limited_to_the_two_participants(self):
        other_buyer = get_user_model().objects.create_user(
            username='user3', email='user3@test.com', password='password'
        )
        outsider = get_user_model().objects.create_user(
            username='user4', email='user4@test.com', password='password'
        )
        Message.objects.create(
            sender=other_buyer, recipient=self.user2, product=self.product, content='From the other buyer'
        )
        url = reverse('api-v1:chat', kwargs={'product_id': self.product.product_id})

        def contents(user):
            self.client.force_authenticate(user=user)
            response = self.client.get(url, {'page_size': 100})
            self.assertEqual(response.status_code, 200)
            return [message['content'] for message in response.data['data']['messages']]

        self.assertEqual(contents(other_buyer), ['From the other buyer'])
        self.assertNotIn('From the other buyer', contents(self.user1))
        self.assertEqual(len(contents(self.user1)), 15)
        self.assertEqual(len(contents(self.user2)), 16)  # The seller takes part in both conversations.
        self.assertEqual(contents(outsider), [])


class ChatConsumerTest(TransactionTestCase):
    async def asyncSetUp(self):
        User = get_user_model()
        self.user1 = await sync_to_async(User.objects.create_user)(username='user1', email='user1@test.com', password='password')
        self.user2 = await sync_to_async(User.objects.create_user)(username='user2', email='user2@test.com', password='password')
        self.category = await Category.objects.acreate(name='Test Category')
        self.product = await Product.objects.acreate(
            name='Test Product',
            user=self.user2,
            category=self.category,
            price=100.0,
            stock=10,
        )

    async def test_connect_authenticated(self):
        await self.asyncSetUp()
        communicator = WebsocketCommunicator(application, f"/ws/chat/room/{self.product.product_id}/")
        communicator.scope['user'] = self.user1
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.disconnect()

    async def test_connect_unauthenticated(self):
        from django.contrib.auth.models import AnonymousUser
        await self.asyncSetUp()
        communicator = WebsocketCommunicator(application, f"/ws/chat/room/{self.product.product_id}/")
        communicator.scope['user'] = AnonymousUser()
        connected, _ = await communicator.connect()
        self.assertFalse(connected)

    async def test_receive_message(self):
        await self.asyncSetUp()
        communicator = WebsocketCommunicator(application, f"/ws/chat/room/{self.product.product_id}/")
        communicator.scope['user'] = self.user1
        connected, _ = await communicator.connect()
        self.assertTrue(connected)

        await communicator.send_to(text_data=json.dumps({
            'message': 'Hello, world!'
        }))

        # First, receive the confirmation message
        confirmation = await communicator.receive_from()
        confirmation_data = json.loads(confirmation)
        self.assertEqual(confirmation_data['type'], 'message_sent')

        # Then, receive the broadcasted message
        response = await communicator.receive_from()
        response_data = json.loads(response)
        self.assertEqual(response_data['sender'], self.user1.username)
        self.assertEqual(response_data['message'], 'Hello, world!')

        await communicator.disconnect()

    async def test_receive_message_seller_to_buyer(self):
        await self.asyncSetUp()
        communicator = WebsocketCommunicator(application, f"/ws/chat/room/{self.product.product_id}/")
        communicator.scope['user'] = self.user2  # Seller
        await self.start_conversation(self.user1)
        connected, _ = await communicator.connect()
        self.assertTrue(connected)

        await communicator.send_to(text_data=json.dumps({
            'message': 'Hello, buyer!',
            'recipient': self.user1.username
        }))

        # First, receive the confirmation message
        confirmation = await communicator.receive_from()
        confirmation_data = json.loads(confirmation)
        self.assertEqual(confirmation_data['type'], 'message_sent')

        # Then, receive the broadcasted message
        response = await communicator.receive_from()
        response_data = json.loads(response)
        self.assertEqual(response_data['sender'], self.user2.username)
        self.assertEqual(response_data['message'], 'Hello, buyer!')

        await communicator.disconnect()

    async def start_conversation(self, buyer):
        await Message.objects.acreate(
            sender=buyer, recipient=self.user2, product=self.product, content='Is this available?'
        )

    async def connect_as(self, user):
        communicator = WebsocketCommunicator(application, f"/ws/chat/room/{self.product.product_id}/")
        communicator.scope['user'] = user
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        return communicator

    async def test_messages_reach_both_participants_and_nobody_else(self):
        await self.asyncSetUp()
        other_buyer = await sync_to_async(get_user_model().objects.create_user)(
            username='user3', email='user3@test.com', password='password'
        )
        buyer = await self.connect_as(self.user1)
        seller = await self.connect_as(self.user2)
        other = await self.connect_as(other_buyer)

        await buyer.send_json_to({'message': 'Hello, seller!'})
        self.assertEqual((await buyer.receive_json_from())['type'], 'message_sent')
        for participant in (buyer, seller):
            event = await participant.receive_json_from()
            self.assertEqual(event['message'], 'Hello, seller!')
            self.assertEqual(event['sender'], 'user1')
            self.assertEqual(event['recipient'], 'user2')

        await seller.send_json_to({'message': 'Hello, buyer!', 'recipient': 'user1'})
        self.assertEqual((await seller.receive_json_from())['type'], 'message_sent')
        for participant in (seller, buyer):
            self.assertEqual((await participant.receive_json_from())['message'], 'Hello, buyer!')

        self.assertTrue(await other.receive_nothing())
        for communicator in (buyer, seller, other):
            await communicator.disconnect()

    async def test_seller_can_only_write_to_people_in_a_conversation(self):
        await self.asyncSetUp()
        seller = await self.connect_as(self.user2)
        for recipient in ('user1', 'user2', 'does-not-exist'):
            await seller.send_json_to({'message': 'Hello!', 'recipient': recipient})
            self.assertEqual(await seller.receive_json_from(), {'error': 'Recipient user not found'})
        self.assertEqual(await Message.objects.acount(), 0)
        await seller.disconnect()

    async def test_seller_can_write_to_someone_who_ordered_the_product(self):
        await self.asyncSetUp()
        order = await Order.objects.acreate(user=self.user1)
        await OrderItem.objects.acreate(order=order, product=self.product)
        seller = await self.connect_as(self.user2)
        await seller.send_json_to({'message': 'Your order is ready', 'recipient': 'user1'})
        self.assertEqual((await seller.receive_json_from())['type'], 'message_sent')
        await seller.disconnect()

    async def test_message_that_cannot_be_saved_is_not_delivered(self):
        await self.asyncSetUp()
        buyer = await self.connect_as(self.user1)
        seller = await self.connect_as(self.user2)
        with patch.object(Message.objects, 'acreate', side_effect=RuntimeError):
            await buyer.send_json_to({'message': 'Hello!'})
            self.assertIn('error', await buyer.receive_json_from())
        self.assertTrue(await seller.receive_nothing())
        await buyer.disconnect()
        await seller.disconnect()

    async def test_malformed_payloads_are_rejected(self):
        await self.asyncSetUp()
        buyer = await self.connect_as(self.user1)
        for text in ('not json', '[]', '"text"', '{}', '{"message": 5}', '{"message": "  "}'):
            await buyer.send_to(text_data=text)
            self.assertIn('error', await buyer.receive_json_from())
        await buyer.disconnect()

    async def test_unknown_product_is_refused(self):
        await self.asyncSetUp()
        for product_id in ('00000000-0000-0000-0000-000000000000', 'abc'):
            communicator = WebsocketCommunicator(application, f"/ws/chat/room/{product_id}/")
            communicator.scope['user'] = self.user1
            connected, _ = await communicator.connect()
            self.assertFalse(connected)
