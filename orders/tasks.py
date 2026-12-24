from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail

from .models import Order


@shared_task
def send_order_confirmation_email(order_id):
    """
    Task to send an e-mail notification when an order is
    successfully created.
    """
    order = Order.objects.get(order_id=order_id)
    if not order.user or not order.user.email:
        return 0
    subject = f'Order nr. {order.order_id}'
    message = (
        f'Dear {order.user.username},\n\n'
        f'You have successfully placed an order. '
        f'Your order ID is {order.order_id}.'
    )
    mail_sent = send_mail(
        subject, message, settings.DEFAULT_FROM_EMAIL, [order.user.email]
    )
    return mail_sent
