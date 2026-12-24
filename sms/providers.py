import logging
from abc import ABC, abstractmethod

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 10  # seconds


class SmsProvider(ABC):
    """
    Sends text messages. The setting SMS_PROVIDER names the class that is used.

    Both methods return a dictionary with `status` 1 on success, or with `error`.
    Do not log codes or phone numbers.
    """

    @abstractmethod
    def send_otp(self, phone, code, template_id):
        pass

    @abstractmethod
    def send_text(self, phone, message):
        pass


class ConsoleSmsProvider(SmsProvider):
    """Print messages instead of sending them. For development only."""

    def send_otp(self, phone, code, template_id):
        return self.send_text(phone, f'Your code is {code}')

    def send_text(self, phone, message):
        print(f'SMS to {phone}: {message}', flush=True)
        return {'status': 1}


class SmsIrProvider(SmsProvider):
    def __init__(self):
        self.api_key = getattr(settings, 'SMS_IR_API_KEY', None)
        self.line_number = getattr(settings, 'SMS_IR_LINE_NUMBER', None)
        self.api_url = 'https://api.sms.ir/v1'

    def _get_headers(self):
        return {
            'Content-Type': 'application/json',
            'X-API-KEY': self.api_key,
        }

    def send_otp(self, phone, code, template_id):
        headers = self._get_headers()
        headers['Accept'] = 'text/plain'
        data = {
            'mobile': phone,
            'templateId': template_id,
            'parameters': [
                {'name': 'CODE', 'value': str(code)},
            ],
        }
        try:
            response = requests.post(f'{self.api_url}/send/verify', json=data, headers=headers, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.error('SMS.ir could not send a one-time code: %s', e)
            return {'error': str(e)}

    def send_text(self, phone, message):
        data = {
            'lineNumber': self.line_number,
            'messageText': message,
            'mobiles': [phone],
        }
        try:
            response = requests.post(
                f'{self.api_url}/send/bulk', json=data, headers=self._get_headers(), timeout=REQUEST_TIMEOUT
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.error('SMS.ir could not send a message: %s', e)
            return {'error': str(e)}
