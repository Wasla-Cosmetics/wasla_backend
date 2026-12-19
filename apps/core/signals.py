from pathlib import Path
from typing import Any

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.files import File
from django.core.files.storage import default_storage
from django.db import models
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from apps.core.audit import (
    changed_field_names,
    current_actor,
    model_snapshot,
    object_representation,
)
from apps.core.models import AuditLog, AuditLogMixin

DEFAULT_MEDIA_NAME = "default.jpeg"
EPHEMERAL_MODEL_LABELS = {
    "accounts.guestuser",
    "orders.cart",
    "orders.cartitem",
    "orders.cartoperation",
}


def ensure_default_media(**kwargs: Any) -> None:
    if default_storage.exists(DEFAULT_MEDIA_NAME):
        return

    source = Path(settings.BASE_DIR) / DEFAULT_MEDIA_NAME
    with source.open("rb") as image:
        default_storage.save(DEFAULT_MEDIA_NAME, File(image, name=DEFAULT_MEDIA_NAME))


def is_audited(instance: models.Model) -> bool:
    return (
        isinstance(instance, AuditLogMixin)
        and not isinstance(instance, AuditLog)
        and instance._meta.label_lower not in EPHEMERAL_MODEL_LABELS
    )


@receiver(pre_save, dispatch_uid="apps.core.audit_pre_save")
def capture_audit_before_save(
    sender: type[models.Model],
    instance: models.Model,
    raw: bool = False,
    using: str = "default",
    update_fields: frozenset[str] | None = None,
    **kwargs: Any,
) -> None:
    if raw or not is_audited(instance) or instance._state.adding:
        return

    previous = sender._default_manager.using(using).filter(pk=instance.pk).first()
    if previous is None:
        return
    instance.__dict__["_audit_previous_snapshot"] = model_snapshot(previous)
    instance.__dict__["_audit_changed_fields"] = changed_field_names(
        previous, instance, update_fields
    )


@receiver(post_save, dispatch_uid="apps.core.audit_post_save")
def write_audit_after_save(
    sender: type[models.Model],
    instance: models.Model,
    created: bool,
    raw: bool = False,
    using: str = "default",
    **kwargs: Any,
) -> None:
    if raw or not is_audited(instance):
        return

    persisted = sender._default_manager.using(using).get(pk=instance.pk)
    snapshot = model_snapshot(persisted)
    previous_snapshot = instance.__dict__.get("_audit_previous_snapshot", {})
    changed_fields = instance.__dict__.get("_audit_changed_fields", set())
    changes = {
        field_name: {
            "from": previous_snapshot.get(field_name),
            "to": snapshot.get(field_name),
        }
        for field_name in changed_fields
    }
    write_audit_log(
        instance=persisted,
        action=AuditLog.Action.CREATE if created else AuditLog.Action.UPDATE,
        snapshot=snapshot,
        changes=changes,
        using=using,
    )


@receiver(post_delete, dispatch_uid="apps.core.audit_post_delete")
def write_audit_after_delete(
    sender: type[models.Model],
    instance: models.Model,
    using: str = "default",
    **kwargs: Any,
) -> None:
    if not is_audited(instance):
        return
    write_audit_log(
        instance=instance,
        action=AuditLog.Action.DELETE,
        snapshot=model_snapshot(instance),
        changes={},
        using=using,
    )


def write_audit_log(
    *,
    instance: models.Model,
    action: str,
    snapshot: dict[str, Any],
    changes: dict[str, Any],
    using: str,
) -> None:
    content_type = ContentType.objects.db_manager(using).get_for_model(
        instance, for_concrete_model=False
    )
    AuditLog.objects.using(using).create(
        content_type=content_type,
        object_id=str(instance.pk),
        model_label=instance._meta.label_lower,
        object_repr=object_representation(instance),
        action=action,
        actor=current_actor(),
        snapshot=snapshot,
        changes=changes,
    )
