from __future__ import annotations

import json
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.http import HttpRequest, HttpResponseBase

REDACTED = "[REDACTED]"
SENSITIVE_FIELD_MARKERS = ("password", "secret", "token", "otp", "session_key")

_current_request: ContextVar[HttpRequest | None] = ContextVar(
    "audit_current_request", default=None
)


class AuditRequestMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        token = _current_request.set(request)
        try:
            return self.get_response(request)
        finally:
            _current_request.reset(token)


def current_actor() -> Any | None:
    request = _current_request.get()
    actor = getattr(request, "user", None) if request else None
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or actor.pk is None
    ):
        return None

    user_model = get_user_model()
    if not isinstance(actor, user_model):
        return None
    if not user_model.objects.filter(pk=actor.pk).exists():
        return None
    return actor


def is_sensitive_field(field_name: str) -> bool:
    normalized = field_name.lower()
    return any(marker in normalized for marker in SENSITIVE_FIELD_MARKERS)


def serialized_field_value(
    field: models.Field[Any, Any], instance: models.Model
) -> Any:
    value = field.value_from_object(instance)
    if is_sensitive_field(field.name):
        return REDACTED if value not in (None, "") else value
    if hasattr(value, "name"):
        value = value.name
    try:
        return json.loads(json.dumps(value, cls=DjangoJSONEncoder))
    except TypeError:
        return str(value)


def model_snapshot(instance: models.Model) -> dict[str, Any]:
    return {
        field.name: serialized_field_value(field, instance)
        for field in instance._meta.concrete_fields
    }


def changed_field_names(
    previous: models.Model,
    current: models.Model,
    update_fields: frozenset[str] | None = None,
) -> set[str]:
    changed = set()
    for field in current._meta.concrete_fields:
        if field.primary_key:
            continue
        if update_fields is not None and not {
            field.name,
            field.attname,
        }.intersection(update_fields):
            continue
        if field.value_from_object(previous) != field.value_from_object(current):
            changed.add(field.name)
    return changed


def object_representation(instance: models.Model) -> str:
    try:
        return str(instance)[:500]
    except (AttributeError, ObjectDoesNotExist):
        return f"{instance._meta.label} {instance.pk}"
