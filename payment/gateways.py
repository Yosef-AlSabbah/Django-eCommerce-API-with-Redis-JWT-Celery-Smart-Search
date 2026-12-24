import logging
from abc import ABC, abstractmethod

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 10  # seconds


class PaymentGateway(ABC):
    @abstractmethod
    def create_payment_request(self, amount, order_id, callback_url):
        pass

    @abstractmethod
    def verify_payment(self, payload_or_authority):
        pass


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
