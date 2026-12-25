from collections import defaultdict

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail

from shop.models import Product

from .models import Order


@shared_task
def send_order_confirmation_email(order_id):
    """
    Task to send an e-mail notification when an order is
    successfully created.
    """
    order = Order.objects.get(order_id=order_id)
    if not order.user or not order.user.has_real_email:
        return 0
    subject = f'Order nr. {order.order_id}'
    message = (
        f'Dear {order.user.username},\n\nYou have successfully placed an order. Your order ID is {order.order_id}.'
    )
    mail_sent = send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [order.user.email])
    return mail_sent


STATUS_MESSAGES = {
    Order.Status.SHIPPED: 'Your order is on its way.',
    Order.Status.CANCELED: 'Your order was canceled. If you already paid, we will return the money.',
}


@shared_task
def send_order_status_email(order_id, status):
    """Tell the customer that an order was shipped or canceled."""
    order = Order.objects.select_related('user').filter(order_id=order_id).first()
    if order is None or not order.user or not order.user.has_real_email:
        return 0
    message = f'Dear {order.user.username},\n\n{STATUS_MESSAGES[status]}\n\nOrder: {order.order_id}'
    if status == Order.Status.SHIPPED and order.shipping_tracking_code:
        message += f'\nTracking code: {order.shipping_tracking_code}'
    subject = f'Order nr. {order.order_id}: {Order.Status(status).label}'
    return send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [order.user.email])


@shared_task
def send_low_stock_email(product_ids):
    """Tell the sellers which of their products are running out."""
    lines = defaultdict(list)
    for product in Product.objects.filter(pk__in=product_ids).select_related('user').order_by('name'):
        if product.user.has_real_email:
            lines[product.user.email].append(f'{product.name}: {product.stock} left')
    for email, products in lines.items():
        message = 'These products are running out:\n\n' + '\n'.join(products)
        send_mail('Low stock', message, settings.DEFAULT_FROM_EMAIL, [email])
    return len(lines)


@shared_task
def cancel_unpaid_orders_task():
    from .services import cancel_unpaid_orders

    return cancel_unpaid_orders()
