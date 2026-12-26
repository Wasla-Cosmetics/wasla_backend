from django.contrib import admin
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.test import RequestFactory, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.admin import GroupAdmin, UserAdmin
from apps.accounts.models import User
from apps.accounts.serializers import ResetPasswordSerializer, UserSerializer
from apps.accounts.tests import RecordingOtpBackend
from apps.accounts.tokens import create_password_reset_token


@override_settings(
    AUTH_OTP_DELIVERY_BACKEND="apps.accounts.tests.RecordingOtpBackend",
    AUTH_OTP_STATIC_CODE="123456",
)
class AccountSecurityRegressionTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        RecordingOtpBackend.messages.clear()
        self.customer = User.objects.create_user(
            phone="01000010001",
            password="StrongPass!123",
            full_name="Customer",
            is_active=True,
        )

    def test_login_throttle_uses_the_identifier_actually_authenticated(self):
        self.customer.email = "customer@example.test"
        self.customer.save(update_fields=["email"])
        for index in range(6):
            result = self.client.post(
                reverse("login"),
                {
                    "phone": f"unused-{index}@example.test",
                    "email": self.customer.email,
                    "password": "incorrect",
                },
                REMOTE_ADDR=f"192.0.2.{index + 1}",
                format="json",
            )
            self.assertEqual(
                result.status_code,
                (
                    status.HTTP_400_BAD_REQUEST
                    if index < 5
                    else status.HTTP_429_TOO_MANY_REQUESTS
                ),
            )

    def test_email_change_invalidates_previously_issued_otp(self):
        self.customer.email = "old@example.test"
        self.customer.save(update_fields=["email"])
        response = self.client.post(reverse("send_otp"), {"phone": self.customer.phone})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.client.force_authenticate(self.customer)
        response = self.client.patch(reverse("profile"), {"email": "new@example.test"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.client.force_authenticate(None)
        response = self.client.post(
            reverse("verify_otp"),
            {"phone": self.customer.phone, "otp": "123456", "action": "reset-password"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.customer.refresh_from_db()
        self.assertIsNone(self.customer.otp)

    def test_deactivated_account_cannot_be_reactivated_by_otp(self):
        self.client.force_authenticate(self.customer)
        response = self.client.post(
            reverse("delete-account"), {"password": "StrongPass!123"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.client.force_authenticate(None)
        response = self.client.post(reverse("send_otp"), {"phone": self.customer.phone})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(RecordingOtpBackend.messages)
        response = self.client.post(
            reverse("verify_otp"),
            {"phone": self.customer.phone, "otp": "123456", "action": "register"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_active)
        self.assertFalse(self.customer.registration_pending)

    def test_malformed_otp_request_is_validation_error(self):
        response = self.client.post(reverse("send_otp"), ["invalid"], format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response = self.client.post(
            reverse("send_otp"), {"phone": {"nested": "bad"}}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_limited_staff_cannot_access_privileged_users_or_groups(self):
        staff = User.objects.create_user(
            phone="01000010002",
            password="StrongPass!123",
            full_name="Support",
            is_staff=True,
            is_active=True,
        )
        privileged = User.objects.create_superuser(
            phone="01000010003",
            password="StrongPass!123",
            full_name="Admin",
            email="admin@example.test",
        )
        staff.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="accounts",
                codename__in=["view_user", "change_user"],
            ),
            *Permission.objects.filter(
                content_type__app_label="auth", codename="change_group"
            ),
        )
        self.client.force_authenticate(staff)
        response = self.client.patch(
            reverse("users-detail", args=[privileged.pk]),
            {"email": "replacement@example.test"},
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        response = self.client.get(reverse("users-list"))
        self.assertEqual(
            [row["id"] for row in response.data["data"]], [self.customer.pk]
        )
        request = RequestFactory().get("/admin/")
        request.user = staff
        self.assertFalse(
            UserAdmin(User, admin.site)
            .get_queryset(request)
            .filter(pk=privileged.pk)
            .exists()
        )
        self.assertFalse(GroupAdmin(Group, admin.site).has_change_permission(request))
        self.client.force_authenticate(None)
        self.client.force_login(staff)
        response = self.client.get(
            reverse("admin:auth_user_password_change", args=[privileged.pk])
        )
        self.assertIn(response.status_code, [302, 403, 404])

    def test_stale_profile_update_does_not_restore_revoked_token_version(self):
        stale = User.objects.get(pk=self.customer.pk)
        self.customer.token_version = 5
        self.customer.save(update_fields=["token_version"])
        serializer = UserSerializer(stale, data={"full_name": "Updated"}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.token_version, 5)
        self.assertEqual(self.customer.full_name, "Updated")

    def test_reset_token_is_rechecked_when_password_is_saved(self):
        token = create_password_reset_token(self.customer)
        data = {
            "reset_token": token,
            "password": "NewStrongPass!456",
            "confirm_password": "NewStrongPass!456",
        }
        first = ResetPasswordSerializer(data=data)
        second = ResetPasswordSerializer(data=data)
        self.assertTrue(first.is_valid(), first.errors)
        self.assertTrue(second.is_valid(), second.errors)
        first.save()
        from rest_framework.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            second.save()
