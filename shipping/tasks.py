import logging

from celery import shared_task
from django.db import transaction

from orders.models import Order
from orders.services import change_status

from .providers import PostexShippingProvider

logger = logging.getLogger(__name__)


@shared_task
def create_postex_shipment_task(order_id):
    order = Order.objects.filter(order_id=order_id).first()
    if order is None or not order.shipping_address:
        logger.warning('No shipment for order %s: it does not exist or has no address', order_id)
        return
    if order.status != Order.Status.PAID or order.postex_shipment_id:
        return  # Not paid, or this task ran before.

    response = PostexShippingProvider().create_shipment(order)
    # The bulk endpoint returns a list of parcels, and we send one.
    if response.get('error') or not response.get('data'):
        return
    shipment = response['data'][0]
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        order.shipping_provider = 'postex'
        order.shipping_tracking_code = shipment.get('tracking_code') or ''
        order.postex_shipment_id = str(shipment.get('id') or '')
        if order.status == Order.Status.PAID:
            change_status(order, Order.Status.PROCESSING, note='Shipment created')
            return
        order.save()
    logger.error('Order %s changed while its shipment was created. Cancel the shipment if needed.', order.pk)
