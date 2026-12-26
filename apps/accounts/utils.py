from typing import Any

from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.request import Request

from apps.accounts.managers import normalize_phone_number
from apps.accounts.models import User
from apps.accounts.otp import REGISTER_OTP, RESET_PASSWORD_OTP, issue_otp
from apps.accounts.serializers import UserSerializer
from apps.accounts.tokens import create_refresh_token
from apps.core.responses import build_response


def handle_otp_for_user(phone: str | None, action: str) -> dict[str, Any]:
    if not phone:
        return build_response(
            status_code=status.HTTP_400_BAD_REQUEST,
            message=_("Phone number is required"),
            data={},
        )

    phone = normalize_phone_number(phone)
    delivery_error = None
    with transaction.atomic():
        user = User.objects.select_for_update().filter(phone=phone).first()
        if user and (
            user.is_active
            or (
                user.registration_pending
                and user.has_usable_password()
                and not user.is_staff
                and not user.is_superuser
            )
        ):
            purpose = RESET_PASSWORD_OTP if user.is_active else REGISTER_OTP
            try:
                issue_otp(user, purpose)
            except APIException as exc:
                delivery_error = exc
        else:
            user = None

    if delivery_error is not None:
        raise delivery_error

    if not user:
        if action == "register":
            return build_response(
                status_code=status.HTTP_404_NOT_FOUND,
                message=_("User not found"),
                data={},
            )
        return build_response(
            status_code=status.HTTP_200_OK,
            message=_("If the account exists, an OTP has been sent."),
            data={},
        )

    if action == "register" and not user.is_active:
        return build_response(
            status_code=status.HTTP_201_CREATED,
            message=_("Registration successful, OTP sent"),
            data={},
        )
    if action == "register":
        return build_response(
            status_code=status.HTTP_200_OK,
            message=_("OTP sent"),
            data={},
        )
    return build_response(
        status_code=status.HTTP_200_OK,
        message=_("If the account exists, an OTP has been sent."),
        data={},
    )


def generate_successful_auth_response(
    user: User, message: object, request: Request
) -> dict[str, Any]:
    refresh = create_refresh_token(user)
    user_data = UserSerializer(user, context={"request": request}).data

    data = {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
        "user": user_data,
    }

    return build_response(status_code=status.HTTP_200_OK, message=message, data=data)
