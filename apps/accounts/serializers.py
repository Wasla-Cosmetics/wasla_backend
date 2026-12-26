import re
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import UploadedFile
from django.core.validators import FileExtensionValidator
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.request import Request
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.managers import login_identifier, normalize_phone_number
from apps.accounts.models import PROFILE_IMAGE_EXTENSIONS, Address, GuestUser, User
from apps.accounts.otp import REGISTER_OTP, RESET_PASSWORD_OTP, clear_otp, verify_otp
from apps.accounts.tokens import (
    get_password_reset_user,
    revoke_user_tokens,
    validate_token_version,
)
from apps.orders.models import DeliveryArea
from apps.orders.serializers import DeliveryAreaSerializer


class AddressSerializer(serializers.ModelSerializer):
    area = DeliveryAreaSerializer(read_only=True)
    area_id = serializers.PrimaryKeyRelatedField(
        source="area",
        queryset=DeliveryArea.objects.filter(is_active=True),
        write_only=True,
    )

    class Meta:
        model = Address
        fields = [
            "id",
            "recipient_name",
            "phone",
            "area",
            "area_id",
            "address_line",
            "building",
            "notes",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def validate_phone(self, value: str) -> str:
        phone = normalize_phone_number(value)
        if not re.fullmatch(r"\+?[0-9]+", phone):
            raise serializers.ValidationError(_("Enter a valid phone number."))
        return phone

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if (
            self.instance
            and self.instance.is_default
            and attrs.get("is_default") is False
        ):
            raise serializers.ValidationError(
                {
                    "is_default": _(
                        "Choose another default address before unsetting this one."
                    )
                }
            )
        return attrs

    @transaction.atomic
    def create(self, validated_data: dict[str, Any]) -> Address:
        user = cast(User, self.context["request"].user)
        User.objects.select_for_update().get(pk=user.pk)
        is_default = validated_data.get("is_default", False)
        if is_default or not Address.objects.filter(user=user).exists():
            for address in Address.objects.filter(user=user, is_default=True):
                address.is_default = False
                address.save(update_fields=["is_default", "updated_at"])
            validated_data["is_default"] = True
        return Address.objects.create(user=user, **validated_data)

    @transaction.atomic
    def update(self, instance: Address, validated_data: dict[str, Any]) -> Address:
        User.objects.select_for_update().get(pk=instance.user_id)
        address = Address.objects.filter(
            pk=instance.pk, user_id=instance.user_id
        ).first()
        if address is None:
            raise NotFound()
        instance = address
        if instance.is_default and validated_data.get("is_default") is False:
            raise serializers.ValidationError(
                {
                    "is_default": _(
                        "Choose another default address before unsetting this one."
                    )
                }
            )
        if validated_data.get("is_default"):
            for address in Address.objects.filter(
                user=instance.user, is_default=True
            ).exclude(pk=instance.pk):
                address.is_default = False
                address.save(update_fields=["is_default", "updated_at"])
        return super().update(instance, validated_data)


class VersionedTokenRefreshSerializer(TokenRefreshSerializer):
    @transaction.atomic
    def validate(self, attrs: Any) -> dict[str, Any]:
        refresh = self.token_class(attrs["refresh"])
        user_id = refresh.get("user_id")
        user = (
            User.objects.select_for_update().filter(pk=user_id, is_active=True).first()
        )

        if user is None:
            raise AuthenticationFailed(_("Invalid refresh token"))

        validate_token_version(user, refresh)
        return super().validate(attrs)


class LoginSerializer(serializers.Serializer):
    phone = serializers.CharField(required=False, allow_blank=True)
    email = serializers.CharField(required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, data: Any) -> dict[str, Any]:
        lookup, identifier = login_identifier(
            str(data.get("phone") or ""), str(data.get("email") or "")
        )
        password = data.get("password")

        if not identifier:
            raise serializers.ValidationError(_("Enter your email or phone number."))

        # Password hash upgrades performed by check_password() must not race
        # a password reset or account deactivation. The login view holds this lock.
        user = User.objects.select_for_update().filter(**{lookup: identifier}).first()

        if user is None:
            User().set_password(password)
            raise serializers.ValidationError(_("Invalid credentials."))

        if not user.check_password(password):
            raise serializers.ValidationError(_("Invalid credentials."))

        if not user.is_active:
            raise serializers.ValidationError(_("Invalid credentials."))

        user.last_login = timezone.now()
        user.save(update_fields=["last_login"])
        data["user"] = user
        return data


class SendOtpSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=255)


class VerifyOtpSerializer(serializers.Serializer):
    phone = serializers.CharField()
    otp = serializers.CharField(trim_whitespace=True)
    action = serializers.ChoiceField(choices=["register", "reset-password"])

    def validate(self, data: Any) -> dict[str, Any]:
        phone = normalize_phone_number(data.get("phone", ""))
        otp = data.get("otp")
        action = data.get("action")

        purpose = REGISTER_OTP if action == "register" else RESET_PASSWORD_OTP
        expected_active = action == "reset-password"
        with transaction.atomic():
            user = (
                User.objects.select_for_update()
                .filter(phone=phone, is_active=expected_active)
                .first()
            )
            eligible = user is not None and (
                expected_active
                or (
                    user.registration_pending
                    and user.has_usable_password()
                    and not user.is_staff
                    and not user.is_superuser
                )
            )
            verified = bool(eligible and user and verify_otp(user, otp, purpose))
            if verified and user and action == "register":
                user.is_active = True
                user.registration_pending = False
                user.last_login = timezone.now()
                user.save(
                    update_fields=["is_active", "registration_pending", "last_login"]
                )

        # Commit failed-attempt counters and expired-code cleanup before raising.
        if not verified:
            raise serializers.ValidationError({"otp": _("Invalid or expired OTP")})

        data["user"] = user
        return data


class ResetPasswordSerializer(serializers.Serializer):
    reset_token = serializers.CharField(write_only=True, trim_whitespace=False)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirm_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, data: Any) -> dict[str, Any]:
        password = data.get("password")
        confirm_password = data.get("confirm_password")
        user = get_password_reset_user(data.get("reset_token"))

        if user is None:
            raise serializers.ValidationError(
                {"reset_token": _("Invalid or expired reset token")}
            )

        if password != confirm_password:
            raise serializers.ValidationError({"password": _("Passwords do not match")})

        try:
            password_validation.validate_password(password, user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc

        data["user"] = user
        return data

    @transaction.atomic
    def save(self, **kwargs: Any) -> User:
        user = get_password_reset_user(
            self.validated_data["reset_token"], for_update=True
        )
        if user is None:
            raise serializers.ValidationError(
                {"reset_token": _("Invalid or expired reset token")}
            )
        password = self.validated_data["password"]
        user.set_password(password)
        user.last_login = timezone.now()
        user.otp = None
        user.otp_purpose = None
        user.otp_expires_at = None
        user.otp_last_sent_at = None
        user.otp_attempts = 0
        user.save(
            update_fields=[
                "password",
                "last_login",
                "otp",
                "otp_purpose",
                "otp_expires_at",
                "otp_last_sent_at",
                "otp_attempts",
            ]
        )
        revoke_user_tokens(user)
        return user


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirm_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, data: Any) -> dict[str, Any]:
        old_password = data.get("old_password")
        new_password = data.get("new_password")
        confirm_password = data.get("confirm_password")

        if new_password != confirm_password:
            raise serializers.ValidationError({"password": _("Passwords do not match")})

        request = cast(Request, self.context.get("request"))
        user = cast(User, request.user)

        if not user.check_password(old_password):
            raise serializers.ValidationError(
                {"password": _("Old password is incorrect")}
            )

        try:
            password_validation.validate_password(new_password, user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc

        data["user"] = user
        return data

    @transaction.atomic
    def save(self, **kwargs: Any) -> User:
        user = User.objects.select_for_update().get(pk=self.validated_data["user"].pk)
        if not user.is_active or not user.check_password(
            self.validated_data["old_password"]
        ):
            raise serializers.ValidationError(
                {"password": _("Old password is incorrect")}
            )
        new_password = self.validated_data["new_password"]
        user.set_password(new_password)
        user.save(update_fields=["password"])
        revoke_user_tokens(user)
        return user


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_refresh(self, value: str) -> str:
        try:
            token = RefreshToken(cast(Any, value))
        except TokenError:
            raise serializers.ValidationError(_("Invalid refresh token")) from None

        request = self.context["request"]
        user_id_claim = token.get("user_id")
        if str(user_id_claim) != str(request.user.pk):
            raise serializers.ValidationError(
                _("Refresh token does not belong to this user.")
            )

        context = cast(dict[str, Any], self.context)
        context["token"] = token
        return value

    def save(self, **kwargs: Any) -> RefreshToken:
        token = self.context["token"]
        token.blacklist()
        return token


class DeleteAccountSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, data: Any) -> dict[str, Any]:
        password = data.get("password")
        request = cast(Request, self.context.get("request"))
        user = cast(User, request.user)

        if not user.check_password(password):
            raise serializers.ValidationError({"password": _("Password is incorrect")})

        return data

    @transaction.atomic
    def save(self, **kwargs: Any) -> User:
        request = cast(Request, self.context.get("request"))
        user = User.objects.select_for_update().get(pk=cast(int, request.user.pk))
        if not user.is_active or not user.check_password(
            self.validated_data["password"]
        ):
            raise serializers.ValidationError({"password": _("Password is incorrect")})
        user.is_active = False
        user.registration_pending = False
        user.set_unusable_password()
        user.otp = None
        user.otp_purpose = None
        user.otp_expires_at = None
        user.otp_last_sent_at = None
        user.otp_attempts = 0
        user.save(
            update_fields=[
                "is_active",
                "registration_pending",
                "password",
                "otp",
                "otp_purpose",
                "otp_expires_at",
                "otp_last_sent_at",
                "otp_attempts",
            ]
        )
        revoke_user_tokens(user)
        return user


class UserSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(read_only=True)
    password = serializers.CharField(
        write_only=True, required=False, trim_whitespace=False
    )

    class Meta:
        model = User
        fields = [
            "id",
            "phone",
            "email",
            "password",
            "full_name",
            "image",
            "marketing_email",
            "marketing_whatsapp",
        ]
        extra_kwargs: dict[str, dict[str, object]] = {
            "phone": {"validators": []},
            "email": {"validators": []},
        }

    def validate(self, attrs: Any) -> dict[str, Any]:
        password = attrs.get("password")
        if "phone" in attrs:
            attrs["phone"] = normalize_phone_number(attrs["phone"])
            if not re.fullmatch(r"\+?[0-9]+", attrs["phone"]):
                raise serializers.ValidationError(
                    {"phone": _("Enter a valid phone number.")}
                )
        if "email" in attrs:
            email_value = attrs.get("email")
            if email_value is None:
                attrs["email"] = None
            else:
                normalized_email = str(email_value).strip().lower()
                attrs["email"] = normalized_email or None
        email = attrs.get("email")

        if self.instance is None and not password:
            raise serializers.ValidationError(
                {"password": _("This field is required.")}
            )

        if password:
            try:
                password_validation.validate_password(
                    password,
                    self.instance
                    or User(
                        **{
                            key: attrs[key]
                            for key in ("phone", "email", "full_name")
                            if key in attrs
                        }
                    ),
                )
            except DjangoValidationError as exc:
                raise serializers.ValidationError(
                    {"password": list(exc.messages)}
                ) from exc

        if email:
            users = User.objects.filter(email__iexact=email)
            if self.instance is not None:
                users = users.exclude(pk=self.instance.pk)

            if users.exists():
                raise serializers.ValidationError({"email": _("Email already exists")})

        return attrs

    def create(self, validated_data: Any) -> User:
        phone = validated_data.get("phone")
        email = validated_data.get("email")

        user = User.objects.filter(phone=phone).first()

        if user:
            raise serializers.ValidationError(
                {"phone": _("Phone number already exists")}
            )

        if email and User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError({"email": _("Email already exists")})

        user_data = dict(validated_data)
        user_data["phone"] = phone
        user_data["email"] = email
        try:
            with transaction.atomic():
                return User.objects.create_user(**user_data)
        except IntegrityError as exc:
            if User.objects.filter(phone=phone).exists():
                raise serializers.ValidationError(
                    {"phone": _("Phone number already exists")}
                ) from exc
            if email and User.objects.filter(email__iexact=email).exists():
                raise serializers.ValidationError(
                    {"email": _("Email already exists")}
                ) from exc
            raise

    def update(self, instance: User, validated_data: Any) -> User:

        if "email" in validated_data:
            email = validated_data["email"]

            if (
                email
                and User.objects.exclude(pk=instance.pk)
                .filter(email__iexact=email)
                .exists()
            ):
                raise serializers.ValidationError({"email": _("Email already exists")})

        if "phone" in validated_data:
            raise serializers.ValidationError(
                {"phone": _("Phone number cannot be changed.")}
            )

        if "password" in validated_data:
            raise serializers.ValidationError(
                {
                    "password": _(
                        "Use the change password endpoint to update the password."
                    )
                }
            )

        email_changed = (
            "email" in validated_data and validated_data["email"] != instance.email
        )
        # Do not overwrite credentials or token state from a stale instance.
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if validated_data:
            try:
                with transaction.atomic():
                    instance.save(update_fields=[*validated_data, "updated_at"])
                    if email_changed:
                        clear_otp(instance)
            except IntegrityError as exc:
                if email := validated_data.get("email"):
                    if (
                        User.objects.exclude(pk=instance.pk)
                        .filter(email__iexact=email)
                        .exists()
                    ):
                        raise serializers.ValidationError(
                            {"email": _("Email already exists")}
                        ) from exc
                raise
        return instance


class UserProfileSerializer(UserSerializer):
    image = serializers.ImageField(
        required=False,
        allow_null=True,
        validators=[
            FileExtensionValidator(allowed_extensions=PROFILE_IMAGE_EXTENSIONS)
        ],
    )

    def validate_image(self, value: UploadedFile | None) -> UploadedFile | None:
        if value is None:
            return value

        if value.size is None or value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError(_("Profile image must not exceed 5 MB."))

        image = value.image  # type: ignore[attr-defined]
        expected_format = {
            ".jpg": "JPEG",
            ".jpeg": "JPEG",
            ".png": "PNG",
            ".webp": "WEBP",
        }.get(Path(value.name or "").suffix.lower())

        if image.format != expected_format:
            raise serializers.ValidationError(
                _("Image content does not match its file extension.")
            )

        if image.width > 4096 or image.height > 4096:
            raise serializers.ValidationError(
                _("Profile image dimensions must not exceed 4096 × 4096 pixels.")
            )

        return value

    def update(self, instance: User, validated_data: Any) -> User:
        previous_name = instance.image.name
        storage = instance.image.storage
        user = super().update(instance, validated_data)

        if (
            "image" in validated_data
            and previous_name
            and previous_name.startswith("users/")
            and previous_name != user.image.name
        ):
            transaction.on_commit(lambda: storage.delete(previous_name), robust=True)
        return user


class GuestUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = GuestUser
        fields = ["id", "session_key", "expires_at"]
        extra_kwargs = {
            "session_key": {"read_only": True},
            "expires_at": {"read_only": True},
        }

    @transaction.atomic
    def create(self, validated_data: Any) -> GuestUser:
        # Checkout locks the same owner row. Lock before collecting related
        # carts/quotes/orders for deletion or detachment.
        expired_ids = list(
            GuestUser.objects.select_for_update()
            .filter(expires_at__lte=timezone.now())
            .order_by("pk")
            .values_list("pk", flat=True)
        )
        GuestUser.objects.filter(pk__in=expired_ids).delete()
        session_key = str(uuid4())
        return GuestUser.objects.create(session_key=session_key)
