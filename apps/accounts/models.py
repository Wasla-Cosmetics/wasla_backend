import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import ClassVar
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.accounts.managers import UserManager, normalize_phone_number
from apps.core.models import TimeStampedModel


def guest_user_expiration() -> datetime:
    return timezone.now() + timedelta(days=settings.GUEST_USER_TTL_DAYS)


PROFILE_IMAGE_EXTENSIONS = ("jpg", "jpeg", "png", "webp")


def user_image_upload_path(instance: "User", filename: str) -> str:
    return f"users/{uuid4().hex}{Path(filename).suffix.lower()}"


class User(AbstractUser, TimeStampedModel):
    username = None  # type: ignore[assignment]
    phone = models.CharField(_("phone"), max_length=255, unique=True)
    email = models.EmailField(
        _("email"), max_length=255, unique=True, null=True, blank=True
    )  # type: ignore[assignment]
    full_name = models.CharField(_("full name"), max_length=255)
    image = models.ImageField(
        _("image"),
        upload_to=user_image_upload_path,
        null=True,
        blank=True,
        validators=[
            FileExtensionValidator(allowed_extensions=PROFILE_IMAGE_EXTENSIONS)
        ],
    )
    marketing_email = models.BooleanField(_("marketing email"), default=False)
    marketing_whatsapp = models.BooleanField(_("marketing WhatsApp"), default=False)
    is_active = models.BooleanField(_("active"), default=False)
    registration_pending = models.BooleanField(default=False, editable=False)
    otp = models.CharField(_("otp"), max_length=128, null=True, blank=True)
    otp_purpose = models.CharField(
        _("otp purpose"),
        max_length=32,
        null=True,
        blank=True,
    )
    otp_expires_at = models.DateTimeField(_("otp expires at"), null=True, blank=True)
    otp_last_sent_at = models.DateTimeField(
        _("otp last sent at"), null=True, blank=True
    )
    otp_attempts = models.PositiveSmallIntegerField(_("otp attempts"), default=0)
    token_version = models.PositiveIntegerField(_("token version"), default=0)
    objects: ClassVar[UserManager] = UserManager()
    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = ["email", "full_name"]

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")

    def clean(self) -> None:
        super().clean()
        self.phone = normalize_phone_number(self.phone)
        if not re.fullmatch(r"\+?[0-9]+", self.phone):
            raise ValidationError({"phone": _("Enter a valid phone number.")})
        self.email = self.email.strip().lower() if self.email else None
        if self.email:
            matches = User.objects.filter(email__iexact=self.email)
            if self.pk is not None:
                matches = matches.exclude(pk=self.pk)
            if matches.exists():
                raise ValidationError({"email": _("Email already exists")})

    def __str__(self) -> str:
        return self.phone


class GuestUser(TimeStampedModel):
    session_key = models.CharField(_("session key"), max_length=40, unique=True)
    expires_at = models.DateTimeField(
        _("expires at"),
        default=guest_user_expiration,
        db_index=True,
    )

    @property
    def is_anonymous(self) -> bool:
        return True

    @property
    def is_authenticated(self) -> bool:
        return False

    class Meta:
        verbose_name = _("guest user")
        verbose_name_plural = _("guest users")

    def __str__(self) -> str:
        return f"Guest {self.pk}"


class Address(TimeStampedModel):
    objects: ClassVar[models.Manager["Address"]]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="addresses",
        on_delete=models.CASCADE,
        verbose_name=_("user"),
    )
    recipient_name = models.CharField(_("recipient name"), max_length=255)
    phone = models.CharField(_("phone"), max_length=32)
    area = models.ForeignKey(
        "orders.DeliveryArea",
        related_name="addresses",
        on_delete=models.PROTECT,
        verbose_name=_("delivery area"),
    )
    address_line = models.CharField(_("address line"), max_length=500)
    building = models.CharField(_("building"), max_length=120, blank=True)
    notes = models.TextField(_("notes"), blank=True)
    is_default = models.BooleanField(_("default"), default=False)

    class Meta:
        ordering = ["-is_default", "-created_at"]
        verbose_name = _("address")
        verbose_name_plural = _("addresses")
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(is_default=True),
                name="one_default_address_per_user",
            )
        ]

    def clean(self) -> None:
        super().clean()
        self.phone = normalize_phone_number(self.phone)
        if not re.fullmatch(r"\+?[0-9]+", self.phone):
            raise ValidationError({"phone": _("Enter a valid phone number.")})

    def __str__(self) -> str:
        return f"{self.recipient_name} - {self.address_line}"
