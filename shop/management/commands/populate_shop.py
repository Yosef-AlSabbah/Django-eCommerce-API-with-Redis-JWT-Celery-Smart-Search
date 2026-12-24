from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from orders.models import Order, OrderItem
from shop.models import Category, Product, Review

User = get_user_model()

SELLER = 'demo-seller'
CUSTOMERS = ['demo-customer-1', 'demo-customer-2', 'demo-customer-3', 'demo-customer-4']
BASKETS = [
    ['iPhone 15 Pro', 'Wireless Headphones'],
    ['MacBook Air M3', 'Wireless Headphones', 'Python Programming Book'],
    ['Python Programming Book', 'JavaScript: The Good Parts'],
    ['Running Shoes', 'Yoga Mat', 'Cotton T-Shirt'],
    ['Garden Tool Set', 'LED Plant Grow Light'],
    ['Cotton T-Shirt', 'Denim Jeans'],
]
CATEGORIES = ['Electronics', 'Clothing', 'Books', 'Home & Garden', 'Sports & Outdoors', 'Health & Beauty']
PRODUCTS = [
    {
        'name': 'iPhone 15 Pro',
        'description': 'Latest iPhone with advanced camera system and A17 Pro chip.',
        'price': Decimal('999.99'),
        'stock': 50,
        'category': 'Electronics',
        'tags': ['smartphone', 'apple', 'mobile', 'technology'],
    },
    {
        'name': 'MacBook Air M3',
        'description': 'Lightweight laptop with M3 chip for exceptional performance.',
        'price': Decimal('1299.99'),
        'stock': 25,
        'category': 'Electronics',
        'tags': ['laptop', 'apple', 'computer', 'productivity'],
    },
    {
        'name': 'Wireless Headphones',
        'description': 'Premium noise-cancelling wireless headphones.',
        'price': Decimal('299.99'),
        'stock': 100,
        'category': 'Electronics',
        'tags': ['audio', 'wireless', 'music', 'headphones'],
    },
    {
        'name': 'Cotton T-Shirt',
        'description': 'Comfortable 100% cotton t-shirt in various colors.',
        'price': Decimal('24.99'),
        'stock': 200,
        'category': 'Clothing',
        'tags': ['clothing', 'cotton', 'casual', 'shirt'],
    },
    {
        'name': 'Denim Jeans',
        'description': 'Classic fit denim jeans made from premium denim.',
        'price': Decimal('79.99'),
        'stock': 75,
        'category': 'Clothing',
        'tags': ['clothing', 'denim', 'jeans', 'casual'],
    },
    {
        'name': 'Python Programming Book',
        'description': 'Comprehensive guide to Python programming for beginners and experts.',
        'price': Decimal('39.99'),
        'stock': 60,
        'category': 'Books',
        'tags': ['book', 'programming', 'python', 'education'],
    },
    {
        'name': 'JavaScript: The Good Parts',
        'description': 'Essential JavaScript concepts and best practices.',
        'price': Decimal('34.99'),
        'stock': 45,
        'category': 'Books',
        'tags': ['book', 'javascript', 'programming', 'web'],
    },
    {
        'name': 'Garden Tool Set',
        'description': 'Complete set of essential gardening tools.',
        'price': Decimal('89.99'),
        'stock': 30,
        'category': 'Home & Garden',
        'tags': ['gardening', 'tools', 'outdoor', 'plants'],
    },
    {
        'name': 'LED Plant Grow Light',
        'description': 'Full spectrum LED grow light for indoor plants.',
        'price': Decimal('159.99'),
        'stock': 40,
        'category': 'Home & Garden',
        'tags': ['lighting', 'plants', 'indoor', 'gardening'],
    },
    {
        'name': 'Running Shoes',
        'description': 'Professional running shoes with advanced cushioning.',
        'price': Decimal('129.99'),
        'stock': 80,
        'category': 'Sports & Outdoors',
        'tags': ['shoes', 'running', 'sports', 'fitness'],
    },
    {
        'name': 'Yoga Mat',
        'description': 'Non-slip yoga mat perfect for all types of yoga practice.',
        'price': Decimal('49.99'),
        'stock': 120,
        'category': 'Sports & Outdoors',
        'tags': ['yoga', 'fitness', 'exercise', 'mat'],
    },
    {
        'name': 'Moisturizing Face Cream',
        'description': 'Hydrating face cream with natural ingredients.',
        'price': Decimal('29.99'),
        'stock': 90,
        'category': 'Health & Beauty',
        'tags': ['skincare', 'beauty', 'moisturizer', 'natural'],
    },
]


class Command(BaseCommand):
    help = 'Create sample categories, products, orders and reviews. It is safe to run more than once.'

    def add_arguments(self, parser):
        parser.add_argument('--clear', action='store_true', help='Delete the products of the demo seller first')
        parser.add_argument('--no-images', action='store_true', help='Do not generate product pictures')
        parser.add_argument('--no-orders', action='store_true', help='Do not create orders and reviews')

    @transaction.atomic
    def handle(self, *args, **options):
        # Nobody can sign in as this user: it has no usable password.
        seller, _ = User.objects.get_or_create(username=SELLER, defaults={'email': 'demo-seller@example.com'})
        if not seller.password:
            seller.set_unusable_password()
            seller.save()

        if options['clear']:
            Order.objects.filter(user__username__in=CUSTOMERS).delete()
            Product.objects.filter(user=seller).delete()

        categories = {}
        for name in CATEGORIES:
            categories[name] = Category.objects.filter(name=name).first() or Category.objects.create(name=name)

        created = 0
        for data in PRODUCTS:
            if Product.objects.filter(user=seller, name=data['name']).exists():
                continue
            product = Product(
                user=seller,
                name=data['name'],
                description=data['description'],
                price=data['price'],
                stock=data['stock'],
                category=categories[data['category']],
            )
            if not options['no_images']:
                product.thumbnail.save('demo.png', self.draw_picture(product.name), save=False)
            product.save()
            product.tags.set(data['tags'])
            created += 1

        if not options['no_orders']:
            self.create_orders(seller)
        self.stdout.write(self.style.SUCCESS(f'{created} products created, {len(PRODUCTS) - created} already there.'))

    def create_orders(self, seller):
        """Past orders and reviews, so that ratings, recommendations and reports have something to show."""
        products = {product.name: product for product in Product.objects.filter(user=seller)}
        now = timezone.now()
        for customer_number, username in enumerate(CUSTOMERS):
            customer, _ = User.objects.get_or_create(
                username=username, defaults={'email': f'{username}@example.com', 'password': make_password(None)}
            )
            if customer.orders.exists():
                continue
            for number, names in enumerate(BASKETS):
                if (number + customer_number) % 3 == 0:
                    continue  # Not everybody buys the same.
                order = Order.objects.create(user=customer, status=Order.Status.DELIVERED)
                for name in names:
                    OrderItem.objects.create(order=order, product=products[name], quantity=1)
                order.calculate_total_payable()
                order.payment_status = Order.PaymentStatus.SUCCESS
                order.save()
                placed = now - timedelta(days=3 * number + customer_number)
                Order.objects.filter(pk=order.pk).update(order_date=placed)
                for change in (Order.Status.PENDING, Order.Status.PAID, Order.Status.DELIVERED):
                    order.history.create(status=change, note='Demo data')
                for name in names:
                    Review.objects.get_or_create(
                        user=customer,
                        product=products[name],
                        defaults={'rating': 3 + (number + customer_number) % 3, 'comment': 'Demo review'},
                    )

    @staticmethod
    def draw_picture(text):
        image = Image.new('RGB', (400, 400), f'hsl({sum(map(ord, text)) % 360}, 45%, 45%)')
        ImageDraw.Draw(image).text((200, 200), text, fill='white', anchor='mm', font_size=26)
        content = BytesIO()
        image.save(content, 'PNG')
        return ContentFile(content.getvalue())
