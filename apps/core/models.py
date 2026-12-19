from datetime import datetime
from typing import ClassVar

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class AuditLogMixin:
    """Marker for domain models whose persistence actions are audited."""


class TimeStampedModel(AuditLogMixin, models.Model):
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        abstract = True


class PublishableModel(AuditLogMixin, models.Model):
    is_published = models.BooleanField(_("published"), default=False, db_index=True)
    published_at = models.DateTimeField(_("published at"), null=True, blank=True)
    unpublished_at = models.DateTimeField(_("unpublished at"), null=True, blank=True)

    class Meta:
        abstract = True

    @classmethod
    def currently_published_q(
        cls,
        prefix: str = "",
        at: datetime | None = None,
    ) -> Q:
        field_prefix = f"{prefix}__" if prefix else ""
        current_time = at or timezone.now()
        return (
            Q(**{f"{field_prefix}is_published": True})
            & (
                Q(**{f"{field_prefix}published_at__isnull": True})
                | Q(**{f"{field_prefix}published_at__lte": current_time})
            )
            & (
                Q(**{f"{field_prefix}unpublished_at__isnull": True})
                | Q(**{f"{field_prefix}unpublished_at__gt": current_time})
            )
        )

    def is_published_at(self, at: datetime | None = None) -> bool:
        current_time = at or timezone.now()
        return bool(
            self.is_published
            and (self.published_at is None or self.published_at <= current_time)
            and (self.unpublished_at is None or self.unpublished_at > current_time)
        )

    def clean(self) -> None:
        super().clean()
        if (
            self.published_at is not None
            and self.unpublished_at is not None
            and self.unpublished_at <= self.published_at
        ):
            raise ValidationError(
                {"unpublished_at": _("Unpublished time must be after published time.")}
            )


class NewsletterSubscriber(TimeStampedModel):
    objects: ClassVar[models.Manager["NewsletterSubscriber"]]

    email = models.EmailField(_("email"), max_length=255, unique=True)
    is_active = models.BooleanField(_("active"), default=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = _("newsletter subscriber")
        verbose_name_plural = _("newsletter subscribers")

    def save(self, *args: object, **kwargs: object) -> None:
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)  # type: ignore[arg-type]

    def __str__(self) -> str:
        return self.email


class ContactMessage(TimeStampedModel):
    objects: ClassVar[models.Manager["ContactMessage"]]

    name = models.CharField(_("name"), max_length=255)
    email = models.EmailField(_("email"), max_length=255)
    phone = models.CharField(_("phone"), max_length=32, blank=True)
    subject = models.CharField(_("subject"), max_length=255, blank=True)
    message = models.TextField(_("message"))
    is_resolved = models.BooleanField(_("resolved"), default=False)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = _("contact message")
        verbose_name_plural = _("contact messages")

    def __str__(self) -> str:
        return f"{self.name} - {self.email}"


class ApiThrottleCacheEntry(models.Model):
    cache_key = models.CharField(max_length=255, primary_key=True)
    value = models.TextField()
    expires = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "api_throttle_cache"
        verbose_name = _("API throttle cache entry")
        verbose_name_plural = _("API throttle cache entries")


class AuditLog(models.Model):
    class Action(models.TextChoices):
        CREATE = "create", _("Create")
        UPDATE = "update", _("Update")
        DELETE = "delete", _("Delete")

    objects: ClassVar[models.Manager["AuditLog"]]

    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="wasla_audit_logs",
    )
    object_id = models.CharField(max_length=255, db_index=True)
    content_object = GenericForeignKey("content_type", "object_id")
    model_label = models.CharField(max_length=255, db_index=True)
    object_repr = models.CharField(max_length=500)
    action = models.CharField(max_length=10, choices=Action.choices, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="audit_logs",
        null=True,
        blank=True,
    )
    snapshot = models.JSONField(default=dict)
    changes = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = _("audit log")
        verbose_name_plural = _("audit logs")
        indexes = [
            models.Index(fields=["content_type", "object_id"]),
            models.Index(fields=["model_label", "action", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.model_label} {self.object_id}: {self.action}"
