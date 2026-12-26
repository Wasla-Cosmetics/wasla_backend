from typing import Any

from django.contrib import admin
from django.contrib.admin.exceptions import NotRegistered
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin

from apps.accounts.forms import (
    WaslaAdminPasswordChangeForm,
    WaslaUserChangeForm,
    WaslaUserCreationForm,
)
from apps.accounts.models import Address, GuestUser, User
from apps.accounts.otp import clear_otp
from apps.accounts.tokens import revoke_user_tokens


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    model = User

    form = WaslaUserChangeForm
    add_form = WaslaUserCreationForm
    change_password_form = WaslaAdminPasswordChangeForm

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

    def get_queryset(self, request: HttpRequest) -> QuerySet[User]:
        queryset = super().get_queryset(request)
        if not request.user.is_superuser:
            queryset = queryset.filter(is_staff=False, is_superuser=False)
        return queryset

    def get_object(
        self, request: HttpRequest, object_id: str, from_field: str | None = None
    ) -> User | None:
        user = super().get_object(request, object_id, from_field)
        if user is not None and request.method == "POST":
            return (
                self.get_queryset(request)
                .select_for_update()
                .filter(pk=user.pk)
                .first()
            )
        return user

    @transaction.atomic
    def user_change_password(
        self, request: HttpRequest, id: str, form_url: str = ""
    ) -> Any:
        return super().user_change_password(request, id, form_url)

    def save_model(
        self, request: HttpRequest, obj: User, form: Any, change: bool
    ) -> None:
        if obj.is_active or obj.is_staff or obj.is_superuser:
            obj.registration_pending = False
        super().save_model(request, obj, form, change)
        if change and (
            {"is_active", "phone", "email"} | self.permission_fields
        ).intersection(form.changed_data):
            clear_otp(obj)
            revoke_user_tokens(obj)

    def has_delete_permission(
        self, request: HttpRequest, obj: User | None = None
    ) -> bool:
        return request.user.is_superuser and super().has_delete_permission(request, obj)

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
    readonly_fields = ["user", "is_default"]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: Address | None = None
    ) -> bool:
        return False

    def get_object(
        self, request: HttpRequest, object_id: str, from_field: str | None = None
    ) -> Address | None:
        address = super().get_object(request, object_id, from_field)
        if address is not None and request.method == "POST":
            User.objects.select_for_update().get(pk=address.user_id)
            return Address.objects.filter(
                pk=address.pk, user_id=address.user_id
            ).first()
        return address


@admin.register(GuestUser)
class GuestUserAdmin(ModelAdmin):
    list_display = (
        "id",
        "expires_at",
        "created_at",
        "updated_at",
    )
    search_fields = ("id",)
    exclude = ("session_key",)
    readonly_fields = (
        "created_at",
        "updated_at",
        "expires_at",
    )
    ordering = ("-created_at",)
    list_per_page = 25

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: GuestUser | None = None
    ) -> bool:
        return False


try:
    admin.site.unregister(Group)
except NotRegistered:
    pass


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    list_per_page = 25

    def has_module_permission(self, request: HttpRequest) -> bool:
        return request.user.is_superuser

    def has_view_permission(
        self, request: HttpRequest, obj: Group | None = None
    ) -> bool:
        return request.user.is_superuser

    def has_add_permission(self, request: HttpRequest) -> bool:
        return request.user.is_superuser

    def has_change_permission(
        self, request: HttpRequest, obj: Group | None = None
    ) -> bool:
        return request.user.is_superuser

    def has_delete_permission(
        self, request: HttpRequest, obj: Group | None = None
    ) -> bool:
        return request.user.is_superuser
