"""Starting and confirming payments."""

import logging
from urllib.parse import urljoin

from django.conf import settings
from django.db import transaction

from orders.models import Order, OrderStatusChange
from orders.services import InsufficientStock, change_status, reserve_stock
from shipping.tasks import create_postex_shipment_task

from .gateways import get_gateway
from .models import Payment

logger = logging.getLogger(__name__)

# Result codes of the gateways
SUCCESS = 100
ALREADY_VERIFIED = 201


class PaymentError(Exception):
    """A payment could not be started or confirmed. The message is meant for the customer."""

    def __init__(self, message, status_code=400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def to_rial(amount):
    """Prices are in Toman and Zibal expects Rial."""
    return int(amount * 10)


def start_payment(order, callback_url):
    """Ask the gateway for a payment and return the address of its payment page."""
    if order.payment_status == Order.PaymentStatus.SUCCESS:
        raise PaymentError('This order has already been paid.')
    if order.status != Order.Status.PENDING:
        raise PaymentError('This order cannot be paid.')
    if not order.stock_reserved:
        for item in order.items.select_related('product'):
            if item.product is None or item.product.stock < item.quantity:
                raise PaymentError(f'Insufficient stock for product: {item.product_name}')

    gateway = get_gateway()
    response = gateway.create_payment_request(
        amount=to_rial(order.total_payable), order_id=order.order_id, callback_url=callback_url
    )
    track_id = response.get('trackId')
    if response.get('result') != SUCCESS or not track_id:
        raise PaymentError('Failed to create payment request.')

    with transaction.atomic():
        Payment.objects.create(
            order=order, gateway=settings.PAYMENT_GATEWAY, track_id=str(track_id), amount=order.total_payable
        )
        order.payment_gateway = settings.PAYMENT_GATEWAY
        order.payment_track_id = str(track_id)
        order.save(update_fields=['payment_gateway', 'payment_track_id', 'updated'])
    return urljoin(callback_url, gateway.get_payment_page(track_id))


def confirm_payment(track_id):
    """
    Ask the gateway for the result of a payment and complete the order.

    The gateway sends the customer here, so this can happen twice, at the same time, or for something
    that was never paid. Only the gateway's answer counts, and only the first confirmation has an effect.
    """
    payment = Payment.objects.filter(track_id=track_id).select_related('order').first()
    if payment is None:
        raise PaymentError('Order not found.', status_code=404)
    if payment.status == Payment.Status.PAID:
        return payment
    if payment.status in (Payment.Status.REVIEW, Payment.Status.REFUNDED):
        raise PaymentError(payment.note or 'This payment was refunded.')

    # Not inside the transaction: a slow gateway must not keep rows locked.
    # The gateway that started the payment, even if new payments use another one by now.
    response = get_gateway(payment.gateway).verify_payment(track_id)
    if response.get('error'):
        # Unknown result. Leave everything as it is, so that the customer can try again.
        raise PaymentError('The payment could not be checked. Please try again.', status_code=503)
    paid = response.get('result') in (SUCCESS, ALREADY_VERIFIED)

    with transaction.atomic():
        # The order first and then the payment, everywhere.
        order = Order.objects.select_for_update().get(pk=payment.order_id)
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        if payment.status not in (Payment.Status.PENDING, Payment.Status.FAILED):
            return payment  # Somebody else was faster.
        if paid:
            error = complete_order(order, payment, response)
        else:
            error = 'Payment verification failed.'
            payment.status = Payment.Status.FAILED
            if order.payment_status != Order.PaymentStatus.SUCCESS:
                order.payment_status = Order.PaymentStatus.FAILED
        payment.save()
        order.save()

    # Raised after the transaction, so that the new status is saved.
    if error:
        raise PaymentError(error)
    return payment


def complete_order(order, payment, response):
    """
    Use a received payment for its order. Returns None, or the reason why the payment needs a review.
    """
    payment.ref_id = str(response.get('refNumber') or '')
    error = None
    amount = response.get('amount')
    if order.payment_status == Order.PaymentStatus.SUCCESS:
        error = 'This order was already paid with another payment. We will contact you about a refund.'
    elif order.status != Order.Status.PENDING:
        error = 'This order can no longer be paid. We will contact you about a refund.'
    elif payment.amount != order.total_payable or (amount is not None and int(amount) != to_rial(payment.amount)):
        error = 'The paid amount does not match the order. We will contact you.'
    else:
        try:
            reserve_stock(order)
        except InsufficientStock as stock_error:
            error = f'Insufficient stock for product: {stock_error.product_name}. We will contact you about a refund.'
            order.payment_status = Order.PaymentStatus.FAILED

    if error:
        payment.status = Payment.Status.REVIEW
        payment.note = error
        logger.error('Payment %s of order %s needs a review: %s', payment.pk, order.pk, error)
        return error

    payment.status = Payment.Status.PAID
    order.payment_status = Order.PaymentStatus.SUCCESS
    order.payment_ref_id = payment.ref_id
    change_status(order, Order.Status.PAID)
    transaction.on_commit(lambda: create_postex_shipment_task.delay(order.pk), robust=True)
    return None


@transaction.atomic
def record_refund(order_id, amount=None, payment_id=None, user=None, note=''):
    """
    Record money that was sent back. The transfer itself is made at the gateway or the bank.

    Without an amount, it is everything that is left of the payment. Without a payment, it is the only
    one of the order that received money.
    """
    order = Order.objects.select_for_update().get(pk=order_id)
    received = order.payments.select_for_update().filter(status__in=(Payment.Status.PAID, Payment.Status.REVIEW))
    if payment_id is not None:
        received = received.filter(pk=payment_id)
    payments = list(received)
    if not payments:
        raise PaymentError('There is no payment to refund.')
    if len(payments) > 1:
        raise PaymentError('This order has several payments. Say which one with "payment_id".')

    payment = payments[0]
    left = payment.amount - payment.refunded_amount
    amount = left if amount is None else amount
    if amount > left:
        raise PaymentError(f'Only {left} of this payment is left.')

    payment.refunded_amount += amount
    if payment.refunded_amount == payment.amount:
        payment.status = Payment.Status.REFUNDED
    payment.save()
    others = order.payments.filter(status__in=(Payment.Status.PAID, Payment.Status.REVIEW)).exclude(pk=payment.pk)
    if payment.status == Payment.Status.REFUNDED and not others.exists():
        order.payment_status = Order.PaymentStatus.REFUNDED
        order.save()
    text = f'Refunded {amount} {order.currency}'
    OrderStatusChange.objects.create(
        order=order, status=order.status, user=user, note=f'{text}: {note}'[:255] if note else text
    )
    return payment
