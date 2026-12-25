import logging
import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.module_loading import import_string
from rest_framework.exceptions import Throttled

from .models import OTPCode

logger = logging.getLogger(__name__)
User = get_user_model()

CODE_LIFETIME = timedelta(minutes=5)
RESEND_DELAY = timedelta(minutes=1)
MAX_CODES_PER_HOUR = 5
MAX_ATTEMPTS = 5


class OTPError(Exception):
    """The code cannot be sent or accepted. The message is meant for the client."""


class CodeNotSent(OTPError):
    pass


def clean_phone(phone):
    """Return the phone number in the form that accounts use, or raise OTPError."""
    phone = ''.join(str(phone).split())
    try:
        User._meta.get_field('phone_number').clean(phone, None)
    except DjangoValidationError as error:
        raise OTPError(error.messages[0]) from None
    return phone


def send_code(phone):
    """
    Send a new one-time code. It replaces the earlier ones for the same number.

    Raises OTPError for an invalid number, Throttled when codes are requested too often, and
    CodeNotSent when the provider fails.
    """
    phone = clean_phone(phone)
    now = timezone.now()
    codes = OTPCode.objects.filter(phone=phone)

    latest = codes.order_by('-created_at').first()
    if latest and now - latest.created_at < RESEND_DELAY:
        raise Throttled(wait=(latest.created_at + RESEND_DELAY - now).total_seconds())
    if codes.filter(created_at__gt=now - timedelta(hours=1)).count() >= MAX_CODES_PER_HOUR:
        raise Throttled(wait=timedelta(hours=1).total_seconds())

    otp = OTPCode.objects.create(
        phone=phone, code=str(secrets.randbelow(900000) + 100000), expires_at=now + CODE_LIFETIME
    )
    provider = import_string(settings.SMS_PROVIDER)()
    if provider.send_otp(phone, otp.code, settings.SMS_IR_OTP_TEMPLATE_ID).get('status') != 1:
        otp.delete()
        raise CodeNotSent('Failed to send OTP')

    codes.exclude(pk=otp.pk).update(used=True)
    codes.filter(created_at__lt=now - timedelta(days=1)).delete()


def verify_code(phone, code):
    """
    Return the user with this phone number if the code is right. A new number gets a new account.

    A code works once, and only a few wrong guesses are allowed for each.
    """
    phone = clean_phone(phone)

    # Errors are raised after the transaction, because the number of attempts has to be saved.
    error = None
    with transaction.atomic():
        otp = OTPCode.objects.select_for_update().filter(phone=phone, used=False).order_by('-created_at').first()
        if otp is None or otp.attempts >= MAX_ATTEMPTS:
            error = OTPError('Invalid OTP')
        elif not constant_time_compare(otp.code, str(code).strip()):
            otp.attempts += 1
            otp.save(update_fields=['attempts'])
            error = OTPError('Invalid OTP')
        elif otp.is_expired():
            error = OTPError('OTP has expired')
        else:
            otp.used = True
            otp.save(update_fields=['used'])
    if error:
        raise error

    user = User.objects.filter(phone_number=phone).first() or create_phone_user(phone)
    if not user.is_active:
        raise OTPError('This account is not active')
    return user


def create_phone_user(phone):
    """Create an account for someone of whom only the phone number is known."""
    name = uuid.uuid4().hex[:16]
    # The e-mail address is required and unique. `.invalid` never receives mail (RFC 2606).
    return User.objects.create_user(
        email=f'{name}@{User.PLACEHOLDER_EMAIL_DOMAIN}', username=f'user_{name}', phone_number=phone
    )
