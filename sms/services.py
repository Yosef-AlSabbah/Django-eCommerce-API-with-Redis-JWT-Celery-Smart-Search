import logging
import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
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
MAX_CODES_PER_DAY = 10
MAX_ATTEMPTS = 5


class OTPError(Exception):
    """The code cannot be sent or accepted. The message is meant for the client."""

    def __init__(self, message):
        self.message = message
        super().__init__(message)


class CodeNotSent(OTPError):
    pass


def clean_phone(phone):
    """Return the phone number in the form that accounts use, or raise OTPError."""
    phone = ''.join(str(phone).split())
    if not phone.isascii():
        raise OTPError('Please write the phone number with the digits 0 to 9.')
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
    # The same number can be written with and without the country code, so the limits compare the end of it.
    ending = phone[-9:]
    lock = f'otp-request:{ending}'
    if not cache.add(lock, 1, timeout=60):
        raise Throttled(wait=RESEND_DELAY.total_seconds())  # Another request is being handled right now.
    try:
        check_limits(ending)
        create_code(phone)
    finally:
        cache.delete(lock)


def check_limits(ending):
    now = timezone.now()
    codes = OTPCode.objects.filter(phone__endswith=ending)
    latest = codes.order_by('-created_at').first()
    if latest and now - latest.created_at < RESEND_DELAY:
        raise Throttled(wait=(latest.created_at + RESEND_DELAY - now).total_seconds())
    for period, limit in ((timedelta(hours=1), MAX_CODES_PER_HOUR), (timedelta(days=1), MAX_CODES_PER_DAY)):
        if codes.filter(created_at__gt=now - period).count() >= limit:
            raise Throttled(wait=timedelta(hours=1).total_seconds())


def create_code(phone):
    now = timezone.now()
    codes = OTPCode.objects.filter(phone=phone)

    otp = OTPCode.objects.create(
        phone=phone, code=str(secrets.randbelow(900000) + 100000), expires_at=now + CODE_LIFETIME
    )
    provider = import_string(settings.SMS_PROVIDER)()
    if provider.send_otp(phone, otp.code, settings.SMS_IR_OTP_TEMPLATE_ID).get('status') != 1:
        otp.delete()
        raise CodeNotSent('Failed to send OTP')

    codes.exclude(pk=otp.pk).update(used=True)
    codes.filter(created_at__lt=now - timedelta(days=1)).delete()


def use_code(phone, code):
    """
    Use up a code and return the phone number, or raise OTPError.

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
    return phone


def release_unconfirmed(phone):
    """Take the number away from an account whose user never showed that it is theirs."""
    User.objects.filter(phone_number=phone, phone_verified=False).update(phone_number=None)


def confirm_phone(user, phone, code):
    """Add a phone number to an account. From then on it can be used to sign in."""
    phone = use_code(phone, code)  # Not in the transaction below, which would undo the count of wrong guesses.
    if User.objects.filter(phone_number=phone, phone_verified=True).exclude(pk=user.pk).exists():
        raise OTPError('Another account uses this phone number.')
    with transaction.atomic():
        release_unconfirmed(phone)
        User.objects.filter(pk=user.pk).update(phone_number=phone, phone_verified=True)


def verify_code(phone, code):
    """Return the user who confirmed this phone number if the code is right. A new number gets a new account."""
    phone = use_code(phone, code)
    user = User.objects.filter(phone_number=phone, phone_verified=True).first()
    if user is None:
        with transaction.atomic():
            release_unconfirmed(phone)
            user = create_phone_user(phone)
    if not user.is_active:
        raise OTPError('This account is not active')
    return user


def create_phone_user(phone):
    """Create an account for someone of whom only the phone number is known."""
    name = uuid.uuid4().hex[:16]
    # The e-mail address is required and unique. `.invalid` never receives mail (RFC 2606).
    return User.objects.create_user(
        email=f'{name}@{User.PLACEHOLDER_EMAIL_DOMAIN}',
        username=f'user_{name}',
        phone_number=phone,
        phone_verified=True,
    )
