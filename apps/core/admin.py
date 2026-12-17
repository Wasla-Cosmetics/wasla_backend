from django.contrib import admin
from django.http import HttpRequest

from apps.core.models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = [
        "created_at",
        "action",
        "model_label",
        "object_repr",
        "actor",
    ]
    list_filter = ["action", "model_label", "created_at"]
    search_fields = ["object_id", "object_repr", "actor__phone", "actor__email"]
    readonly_fields = [
        "created_at",
        "action",
        "actor",
        "content_type",
        "object_id",
        "model_label",
        "object_repr",
        "snapshot",
        "changes",
    ]
    list_select_related = ["actor", "content_type"]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: AuditLog | None = None
    ) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: AuditLog | None = None
    ) -> bool:
        return False
