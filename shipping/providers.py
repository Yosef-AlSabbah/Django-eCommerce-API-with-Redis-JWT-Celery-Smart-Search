import logging
from abc import ABC, abstractmethod
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 10  # seconds


def get_weight(order):
    """
    The weight of an order, from the "Weight" attribute of its products. A product without that attribute,
    or with one that is not a number, counts with DEFAULT_PRODUCT_WEIGHT.
    """
    total = Decimal(0)
    for item in order.items.select_related('product').prefetch_related('product__attributes__attribute'):
        weight = None
        if item.product:
            for attribute in item.product.attributes.all():
                if attribute.attribute.name.lower() == 'weight':
                    weight = to_decimal(attribute.value)
        if weight is None:
            weight = settings.DEFAULT_PRODUCT_WEIGHT
        total += weight * item.quantity
    return int(total)


def to_decimal(value):
    # Values that come from the first attribute migration are JSON inside JSON, such as '"1.5"'.
    try:
        number = Decimal(str(value).strip('"'))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number >= 0 else None


class ShippingProvider(ABC):
    """
    A shipping company. To add one, write a subclass and list it in the setting SHIPPING_PROVIDERS.

    Every method returns a dictionary with the answer in `data`, or with `error`.
    """

    @abstractmethod
    def create_shipment(self, order):
        """`data` is a list with one shipment: its `id` and `tracking_code`."""

    @abstractmethod
    def get_shipping_quote(self, order):
        """`data` is a list of offers with a `price`. The first one is used."""

    @abstractmethod
    def get_cities(self):
        """`data` is a list of cities with the `id` that addresses use as `city_code`."""

    @abstractmethod
    def get_shipment_tracking(self, tracking_code):
        pass

    @abstractmethod
    def cancel_shipment(self, tracking_code):
        pass


def get_provider():
    return import_string(settings.SHIPPING_PROVIDERS[settings.SHIPPING_PROVIDER])()


class PostexShippingProvider(ShippingProvider):
    def __init__(self):
        self.api_key = settings.POSTEX_API_KEY
        self.api_url = 'https://api.postex.ir/api'

    def create_shipment(self, order):
        address = order.shipping_address
        parcel = {
            "to": {
                "contact": {"name": address['receiver_name'], "mobile": address['receiver_phone']},
                "location": {
                    "address": address['full_address'],
                    "city_code": address['city_code'],
                    "postal_code": address['postal_code'],
                },
            },
            "parcel_items": [{"name": item.product_name, "count": item.quantity} for item in order.items.all()],
            "parcel_properties": {"total_weight": get_weight(order), "total_value": int(order.total_payable)},
        }
        return self._request(
            'POST',
            'parcels/bulk',
            f'create a shipment for order {order.order_id}',
            json={"collection_type": "pick_up", "parcels": [parcel]},
        )

    def get_shipment_tracking(self, tracking_code):
        # The documentation is a bit ambiguous here, assuming courier is 'postex'
        return self._request('GET', f'tracking/events/postex/{tracking_code}', f'track {tracking_code}')

    def get_shipping_quote(self, order):
        parcel = {
            "to_city_code": order.shipping_address['city_code'],
            "total_weight": get_weight(order),
            "total_value": int(order.total_payable),
        }
        return self._request(
            'POST',
            'shipping/quotes',
            f'get a quote for order {order.order_id}',
            json={
                "collection_type": "pick_up",
                "from_city_code": settings.POSTEX_FROM_CITY_CODE,
                "parcels": [parcel],
            },
        )

    def cancel_shipment(self, tracking_code):
        return self._request('DELETE', f'parcels/{tracking_code}', f'cancel shipment {tracking_code}')

    def get_cities(self):
        return self._request('GET', 'locality/cities/all', 'get the cities')

    def _request(self, method, path, purpose, **kwargs):
        """Send a request and return the answer, or {'error': reason}. Keys and customer data are not logged."""
        if not self.api_key:
            logger.warning('POSTEX_API_KEY is not set, could not %s', purpose)
            return {'error': 'The shipping provider is not configured.'}
        try:
            response = requests.request(
                method,
                f'{self.api_url}/v1/{path}',
                headers={'x-api-key': self.api_key},
                timeout=REQUEST_TIMEOUT,
                **kwargs,
            )
            response.raise_for_status()
            result = response.json()
        except requests.exceptions.RequestException as e:
            logger.error('Postex could not %s: %s', purpose, e)
            return {'error': str(e)}
        logger.info('Postex: %s, done', purpose)
        return result


class DummyShippingProvider(ShippingProvider):
    """A stand-in for development. Nothing is shipped. The production settings do not allow it."""

    def create_shipment(self, order):
        return {'data': [{'id': f'dummy-{order.pk}', 'tracking_code': f'DUMMY{order.pk.hex[:10].upper()}'}]}

    def get_shipping_quote(self, order):
        units = sum(item.quantity for item in order.items.all())
        return {'data': [{'price': 10 + 2 * units}]}

    def get_cities(self):
        return {'data': [{'id': 1, 'name': 'Gaza'}, {'id': 2, 'name': 'Rafah'}]}

    def get_shipment_tracking(self, tracking_code):
        return {'data': [{'status': 'created'}]}

    def cancel_shipment(self, tracking_code):
        return {'data': []}
