from typing import Any, cast

from django.db import transaction
from django.db.models import QuerySet
from django.db.models.deletion import ProtectedError
from django.utils.translation import gettext as _
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import CreateAPIView, RetrieveUpdateAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts.models import Address, GuestUser, User
from apps.accounts.serializers import (
    AddressSerializer,
    ChangePasswordSerializer,
    DeleteAccountSerializer,
    GuestUserSerializer,
    LoginSerializer,
    LogoutSerializer,
    ResetPasswordSerializer,
    SendOtpSerializer,
    UserProfileSerializer,
    UserSerializer,
    VerifyOtpSerializer,
    VersionedTokenRefreshSerializer,
)
from apps.accounts.throttles import (
    AuthIPRateThrottle,
    AuthPhoneRateThrottle,
    GuestUserRateThrottle,
)
from apps.accounts.tokens import create_password_reset_token
from apps.accounts.utils import (
    generate_successful_auth_response,
    handle_otp_for_user,
)
from apps.core.exceptions import Conflict
from apps.core.permissions import DjangoModelPermissionsWithView
from apps.core.responses import build_response

AUTH_THROTTLES = [AuthIPRateThrottle, AuthPhoneRateThrottle]


class VersionedTokenRefreshView(TokenRefreshView):
    serializer_class = VersionedTokenRefreshSerializer
    throttle_classes = AUTH_THROTTLES


class RegisterView(APIView):
    serializer_class = UserSerializer
    permission_classes = [AllowAny]
    throttle_classes = AUTH_THROTTLES

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.serializer_class(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            user = serializer.save()
            response = handle_otp_for_user(user.phone, "register")
        return Response(response, status=response["status"])


class LoginView(APIView):
    serializer_class = LoginSerializer
    permission_classes = [AllowAny]
    throttle_classes = AUTH_THROTTLES

    @transaction.atomic
    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.serializer_class(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        response = generate_successful_auth_response(
            user, _("Login successful"), self.request
        )
        return Response(response, status=response["status"])


class SendOtpView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = AUTH_THROTTLES

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = SendOtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        response = handle_otp_for_user(serializer.validated_data["phone"], "send-otp")
        return Response(response, status=response["status"])


class VerifyOtpView(APIView):
    serializer_class = VerifyOtpSerializer
    permission_classes = [AllowAny]
    throttle_classes = AUTH_THROTTLES

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.serializer_class(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        if serializer.validated_data["action"] == "reset-password":
            response = build_response(
                status_code=status.HTTP_200_OK,
                message=_("OTP verified"),
                data={"reset_token": create_password_reset_token(user)},
            )
        else:
            response = generate_successful_auth_response(
                user, _("OTP verified"), self.request
            )
        return Response(response, status=response["status"])


class ResetPasswordView(APIView):
    serializer_class = ResetPasswordSerializer
    permission_classes = [AllowAny]
    throttle_classes = AUTH_THROTTLES

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.serializer_class(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        response = build_response(
            status_code=status.HTTP_200_OK,
            message=_("Password reset successfully"),
            data={},
        )
        return Response(response, status=response["status"])


class AddressViewSet(ModelViewSet):
    serializer_class = AddressSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self) -> QuerySet[Address]:
        return Address.objects.filter(
            user=cast(User, self.request.user)
        ).select_related("area")

    @transaction.atomic
    def perform_destroy(self, instance: Address) -> None:
        user = instance.user
        User.objects.select_for_update().get(pk=user.pk)
        address = Address.objects.filter(pk=instance.pk, user=user).first()
        if address is None:
            raise NotFound()
        was_default = address.is_default
        try:
            address.delete()
        except ProtectedError as exc:
            raise Conflict(
                {"address": _("This address is used by an existing checkout or order.")}
            ) from exc
        if was_default:
            replacement = (
                Address.objects.filter(user=user).order_by("-created_at").first()
            )
            if replacement:
                replacement.is_default = True
                replacement.save(update_fields=["is_default", "updated_at"])


class UserProfileView(RetrieveUpdateAPIView):
    serializer_class = UserProfileSerializer
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().update(request, *args, **kwargs)

    def get_object(self) -> User:
        if self.request.method in {"PUT", "PATCH"}:
            return User.objects.select_for_update().get(
                pk=cast(int, self.request.user.pk)
            )
        return cast(User, self.request.user)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ChangePasswordSerializer

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.serializer_class(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        response = build_response(
            status_code=status.HTTP_200_OK,
            message=_("Password changed successfully"),
            data={},
        )
        return Response(response, status=response["status"])


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = LogoutSerializer

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.serializer_class(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        response = build_response(
            status_code=status.HTTP_200_OK,
            message=_("Logout successful"),
            data={},
        )
        return Response(response, status=response["status"])


class DeleteAccountView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DeleteAccountSerializer

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.serializer_class(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        response = build_response(
            status_code=status.HTTP_200_OK,
            message=_("Account deleted successfully"),
            data={},
        )
        return Response(response, status=response["status"])


class UserViewSet(ModelViewSet):
    queryset = User.objects.order_by("-created_at", "-id")
    serializer_class = UserSerializer
    permission_classes = [DjangoModelPermissionsWithView]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["phone"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self) -> QuerySet[User]:
        queryset = super().get_queryset()
        if not self.request.user.is_superuser:
            queryset = queryset.filter(is_staff=False, is_superuser=False)
        if self.action == "partial_update":
            queryset = queryset.select_for_update()
        return queryset

    @transaction.atomic
    def update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().update(request, *args, **kwargs)


class GuestUserCreateView(CreateAPIView):
    queryset = GuestUser.objects.all()
    serializer_class = GuestUserSerializer
    permission_classes = [AllowAny]
    throttle_classes = [GuestUserRateThrottle]
