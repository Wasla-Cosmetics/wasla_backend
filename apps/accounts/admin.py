from typing import Any

from django.contrib import admin
from django.contrib.admin.exceptions import NotRegistered
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin
from unfold.forms import AdminPasswordChangeForm

from apps.accounts.forms import (
    WaslaUserChangeForm,
    WaslaUserCreationForm,
)
from apps.accounts.models import Address, GuestUser, User


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    model = User

    form = WaslaUserChangeForm
    add_form = WaslaUserCreationForm
    change_password_form = AdminPasswordChangeForm

    list_display = (
        "phone",
        "email",
        "full_name",
        "is_active",
        "is_staff",
        "created_at",
    )
    list_filter = (
        "is_active",
        "is_staff",
        "is_superuser",
        "groups",
        "created_at",
    )
    search_fields = ("phone", "email", "full_name")
    ordering = ("-created_at",)
    readonly_fields = (
        "created_at",
        "updated_at",
        "last_login",
        "date_joined",
        "otp",
        "otp_purpose",
        "otp_expires_at",
        "otp_last_sent_at",
        "otp_attempts",
        "token_version",
    )
    list_per_page = 25
    list_filter_submit = True

    fieldsets = (
        (
            _("Account"),
            {
                "fields": (
                    "phone",
                    "password",
                    "is_active",
                )
            },
        ),
        (
            _("Personal information"),
            {
                "fields": (
                    "email",
                    "full_name",
                    "image",
                    "marketing_email",
                    "marketing_whatsapp",
                )
            },
        ),
        (
            _("Security information"),
            {
                "classes": ("collapse",),
                "fields": (
                    "otp",
                    "otp_purpose",
                    "otp_expires_at",
                    "otp_last_sent_at",
                    "otp_attempts",
                    "token_version",
                ),
            },
        ),
        (
            _("Permissions"),
            {
                "fields": (
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        (
            _("Important dates"),
            {
                "fields": (
                    "last_login",
                    "date_joined",
                    "created_at",
                    "updated_at",
                )
            },
        ),
    )

    add_fieldsets = (
        (
            _("Create user"),
            {
                "classes": ("wide",),
                "fields": (
                    "phone",
                    "email",
                    "full_name",
                    "image",
                    "password1",
                    "password2",
                    "is_active",
                    "is_staff",
                    "is_superuser",
                ),
            },
        ),
    )

    permission_fields = {"is_staff", "is_superuser", "groups", "user_permissions"}

    def get_fieldsets(self, request: HttpRequest, obj: Any = None) -> list[Any]:
        fieldsets = list(super().get_fieldsets(request, obj))
        if request.user.is_superuser:
            return fieldsets
        restricted: list[Any] = []
        for name, options in fieldsets:
            fields = tuple(
                field
                for field in options.get("fields", ())
                if field not in self.permission_fields
            )
            if fields:
                restricted.append((name, {**options, "fields": fields}))
        return restricted


@admin.register(Address)
class AddressAdmin(ModelAdmin):
    list_display = ["recipient_name", "phone", "area", "user", "is_default"]
    list_filter = ["area", "is_default"]
    search_fields = ["recipient_name", "phone", "user__phone"]


@admin.register(GuestUser)
class GuestUserAdmin(ModelAdmin):
    list_display = (
        "id",
        "session_key",
        "expires_at",
        "created_at",
        "updated_at",
    )
    search_fields = ("session_key",)
    readonly_fields = (
        "session_key",
        "created_at",
        "updated_at",
        "expires_at",
    )
    ordering = ("-created_at",)
    list_per_page = 25


try:
    admin.site.unregister(Group)
except NotRegistered:
    pass


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    list_per_page = 25
