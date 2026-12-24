import logging
import uuid
from abc import ABC, abstractmethod

import requests
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 10  # seconds


class PaymentGateway(ABC):
    """
    A payment provider. To add one, write a subclass and list it in the setting PAYMENT_GATEWAYS.

    Both requests return a dictionary with a `result` code: 100 for success and 201 for a payment that
    was already verified. If the provider gave no usable answer, they return `error` instead.
    """

    @abstractmethod
    def create_payment_request(self, amount, order_id, callback_url):
        """Announce a payment in Rial. The answer contains the `trackId` that identifies it."""

    @abstractmethod
    def verify_payment(self, payload_or_authority):
        """Ask whether the payment with this track id was made. Can contain `refNumber` and `amount`."""

    @abstractmethod
    def get_payment_page(self, track_id):
        """The address where the customer pays."""


def get_gateway(name=None):
    """The gateway with this name, or the one for new payments."""
    return import_string(settings.PAYMENT_GATEWAYS[name or settings.PAYMENT_GATEWAY])()


class ZibalGateway(PaymentGateway):
    """https://help.zibal.ir/IPG/API/"""

    def __init__(self):
        self.merchant_id = settings.ZIBAL_MERCHANT_ID
        self.api_url = 'https://gateway.zibal.ir/v1'

    def create_payment_request(self, amount, order_id, callback_url):
        return self._post(
            'request', {'amount': amount, 'orderId': str(order_id), 'callbackUrl': callback_url}, f'order {order_id}'
        )

    def verify_payment(self, payload_or_authority):
        return self._post('verify', {'trackId': payload_or_authority}, f'payment {payload_or_authority}')

    def get_payment_page(self, track_id):
        return f'https://gateway.zibal.ir/start/{track_id}'

    def _post(self, action, data, subject):
        """Send a request and return the answer, or {'error': reason}. Keys and customer data are not logged."""
        if not self.merchant_id:
            logger.error('ZIBAL_MERCHANT_ID is not set')
            return {'error': 'The payment gateway is not configured.'}
        try:
            response = requests.post(
                f'{self.api_url}/{action}', json={'merchant': self.merchant_id, **data}, timeout=REQUEST_TIMEOUT
            )
            response.raise_for_status()
            result = response.json()
        except requests.exceptions.RequestException as e:
            logger.error('Zibal %s for %s failed: %s', action, subject, e)
            return {'error': str(e)}
        logger.info('Zibal %s for %s: result %s', action, subject, result.get('result'))
        return result


class DummyGateway(PaymentGateway):
    """
    A stand-in for development. It shows a page with the buttons "Pay" and "Decline", and nobody pays.
    The production settings do not allow it.
    """

    LIFETIME = 60 * 60

    def create_payment_request(self, amount, order_id, callback_url):
        track_id = uuid.uuid4().hex
        self.save(track_id, {'amount': amount, 'order_id': str(order_id), 'callback_url': callback_url})
        return {'result': 100, 'trackId': track_id}

    def verify_payment(self, payload_or_authority):
        payment = self.get(payload_or_authority)
        if payment is None or payment.get('status') != 'paid':
            return {'result': 202}
        return {'result': 100, 'amount': payment['amount'], 'refNumber': f'dummy-{payload_or_authority[:8]}'}

    def get_payment_page(self, track_id):
        # The page belongs to this site, so its address needs no domain. See start_payment.
        return reverse('payment:dummy', args=[track_id])

    def get(self, track_id):
        return cache.get(f'dummy-payment:{track_id}')

    def save(self, track_id, payment):
        cache.set(f'dummy-payment:{track_id}', payment, self.LIFETIME)
