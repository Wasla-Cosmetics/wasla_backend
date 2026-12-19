import json
from datetime import timedelta
from secrets import randbelow
from smtplib import SMTPException
from typing import Protocol, cast
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.utils import timezone
from django.utils.module_loading import import_string
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import APIException

from apps.accounts.models import User

REGISTER_OTP = "register"
RESET_PASSWORD_OTP = "reset-password"


class OtpDeliveryUnavailable(APIException):
    status_code = 503
    default_detail = _("OTP delivery is temporarily unavailable.")
    default_code = "otp_delivery_unavailable"


class OtpCooldownActive(APIException):
    status_code = 429
    default_detail = _("Please wait before requesting another verification code.")
    default_code = "otp_cooldown_active"


class OtpDeliveryBackend(Protocol):
    def send(self, user: User, otp: str) -> None: ...


class UnconfiguredOtpDeliveryBackend:
    def send(self, user: User, otp: str) -> None:
        raise OtpDeliveryUnavailable()


class EmailOtpDeliveryBackend:
    def send(self, user: User, otp: str) -> None:
        if not user.email:
            raise OtpDeliveryUnavailable()
        try:
            sent_count = send_mail(
                _("Your Wasla verification code"),
                _(
                    "Your verification code is %(otp)s. "
                    "It expires in %(minutes)s minutes."
                )
                % {"otp": otp, "minutes": settings.AUTH_OTP_TTL_MINUTES},
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
            )
        except (OSError, SMTPException) as exc:
            raise OtpDeliveryUnavailable() from exc
        if sent_count != 1:
            raise OtpDeliveryUnavailable()


class WebhookOtpDeliveryBackend:
    def send(self, user: User, otp: str) -> None:
        payload = json.dumps({"phone": user.phone, "otp": otp}).encode("utf-8")
        request = Request(
            settings.AUTH_OTP_WEBHOOK_URL,
            data=payload,
            headers={
                "Authorization": f"Bearer {settings.AUTH_OTP_WEBHOOK_TOKEN}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urlopen(
                request,
                timeout=settings.AUTH_OTP_WEBHOOK_TIMEOUT_SECONDS,
            ) as response:
                if response.status >= 400:
                    raise OtpDeliveryUnavailable()
        except (OSError, URLError) as exc:
            raise OtpDeliveryUnavailable() from exc


def generate_otp() -> str:
    if settings.AUTH_OTP_STATIC_CODE:
        return settings.AUTH_OTP_STATIC_CODE
    return f"{randbelow(1_000_000):06d}"


def get_delivery_backend() -> OtpDeliveryBackend:
    backend_class = import_string(settings.AUTH_OTP_DELIVERY_BACKEND)
    return cast(OtpDeliveryBackend, backend_class())


def clear_otp(user: User) -> None:
    user.otp = None
    user.otp_purpose = None
    user.otp_expires_at = None
    user.otp_last_sent_at = None
    user.otp_attempts = 0
    user.save(
        update_fields=[
            "otp",
            "otp_purpose",
            "otp_expires_at",
            "otp_last_sent_at",
            "otp_attempts",
        ]
    )


def issue_otp(user: User, purpose: str) -> None:
    now = timezone.now()
    if (
        user.otp_last_sent_at is not None
        and (now - user.otp_last_sent_at).total_seconds()
        < settings.AUTH_OTP_RESEND_SECONDS
    ):
        raise OtpCooldownActive()

    otp = generate_otp()
    user.otp = make_password(otp)
    user.otp_purpose = purpose
    user.otp_expires_at = now + timedelta(minutes=settings.AUTH_OTP_TTL_MINUTES)
    user.otp_last_sent_at = now
    user.otp_attempts = 0
    user.save(
        update_fields=[
            "otp",
            "otp_purpose",
            "otp_expires_at",
            "otp_last_sent_at",
            "otp_attempts",
        ]
    )

    try:
        get_delivery_backend().send(user, otp)
    except Exception:
        clear_otp(user)
        raise


def verify_otp(user: User, otp: str, purpose: str) -> bool:
    now = timezone.now()
    if not user.otp or user.otp_purpose != purpose or user.otp_expires_at is None:
        return False

    if user.otp_expires_at <= now:
        clear_otp(user)
        return False

    if not check_password(otp, user.otp):
        user.otp_attempts += 1
        if user.otp_attempts >= settings.AUTH_OTP_MAX_ATTEMPTS:
            clear_otp(user)
        else:
            user.save(update_fields=["otp_attempts"])
        return False

    clear_otp(user)
    return True
