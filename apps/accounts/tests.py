import json
from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import Permission
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, APITestCase
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.orders.models import CheckoutQuote, DeliveryArea

from .models import Address, GuestUser
from .otp import (
    EmailOtpDeliveryBackend,
    OtpDeliveryUnavailable,
    WebhookOtpDeliveryBackend,
)
from .throttles import AuthIPRateThrottle, AuthPhoneRateThrottle, GuestUserRateThrottle
from .tokens import create_password_reset_token, create_refresh_token


class RecordingOtpBackend:
    messages = []

    def send(self, user, otp):
        self.messages.append({"phone": user.phone, "email": user.email, "otp": otp})


class EmailOtpDeliveryBackendTests(SimpleTestCase):
    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@wasla.test",
        AUTH_OTP_TTL_MINUTES=10,
    )
    def test_sends_otp_to_users_registered_email(self):
        user = SimpleNamespace(email="customer@example.com")

        EmailOtpDeliveryBackend().send(user, "654321")

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["customer@example.com"])
        self.assertEqual(message.from_email, "no-reply@wasla.test")
        self.assertEqual(message.subject, "Your Wasla verification code")
        self.assertIn("654321", message.body)
        self.assertIn("10 minutes", message.body)

    @patch("apps.accounts.otp.send_mail", side_effect=OSError)
    def test_reports_smtp_connection_failures_as_unavailable(self, mocked_send_mail):
        user = SimpleNamespace(email="customer@example.com")

        with self.assertRaises(OtpDeliveryUnavailable):
            EmailOtpDeliveryBackend().send(user, "654321")


class WebhookOtpDeliveryBackendTests(SimpleTestCase):
    @override_settings(
        AUTH_OTP_WEBHOOK_URL="https://sms.example.com/otp",
        AUTH_OTP_WEBHOOK_TOKEN="secret-token",
        AUTH_OTP_WEBHOOK_TIMEOUT_SECONDS=4,
    )
    @patch("apps.accounts.otp.urlopen")
    def test_sends_otp_to_configured_https_webhook(self, mocked_urlopen):
        response = MagicMock(status=202)
        mocked_urlopen.return_value.__enter__.return_value = response

        user = SimpleNamespace(phone="+201000000001")
        WebhookOtpDeliveryBackend().send(user, "654321")

        request = mocked_urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://sms.example.com/otp")
        self.assertEqual(
            json.loads(request.data),
            {"phone": "+201000000001", "otp": "654321"},
        )
        self.assertEqual(request.get_header("Authorization"), "Bearer secret-token")
        self.assertEqual(mocked_urlopen.call_args.kwargs["timeout"], 4)


@override_settings(
    REST_FRAMEWORK={
        **settings.REST_FRAMEWORK,
        "NUM_PROXIES": 0,
    }
)
class AuthIPRateThrottleTests(SimpleTestCase):
    def test_direct_requests_ignore_untrusted_forwarded_for_header(self):
        request = APIRequestFactory().post(
            "/api/login/",
            {},
            REMOTE_ADDR="192.0.2.10",
            HTTP_X_FORWARDED_FOR="203.0.113.99",
        )

        self.assertEqual(AuthIPRateThrottle().get_ident(request), "192.0.2.10")

    @override_settings(
        REST_FRAMEWORK={
            **settings.REST_FRAMEWORK,
            "NUM_PROXIES": 2,
        }
    )
    def test_deployed_requests_ignore_values_before_trusted_proxy_chain(self):
        throttle = AuthIPRateThrottle()
        first_request = APIRequestFactory().post(
            "/api/login/",
            {},
            REMOTE_ADDR="172.18.0.2",
            HTTP_X_FORWARDED_FOR="203.0.113.1, 192.0.2.10, 127.0.0.1",
        )
        second_request = APIRequestFactory().post(
            "/api/login/",
            {},
            REMOTE_ADDR="172.18.0.2",
            HTTP_X_FORWARDED_FOR="203.0.113.2, 192.0.2.10, 127.0.0.1",
        )

        self.assertEqual(throttle.get_ident(first_request), "192.0.2.10")
        self.assertEqual(
            throttle.get_cache_key(first_request, None),
            throttle.get_cache_key(second_request, None),
        )

    def test_phone_throttle_applies_to_multipart_form_requests(self):
        factory = APIRequestFactory()
        first_request = Request(
            factory.post(
                "/api/login/",
                {"phone": "00 20 (100) 000-0090"},
                REMOTE_ADDR="192.0.2.10",
            ),
            parsers=[FormParser(), MultiPartParser()],
        )
        second_request = Request(
            factory.post(
                "/api/login/",
                {"phone": "+201000000090"},
                REMOTE_ADDR="192.0.2.11",
            ),
            parsers=[FormParser(), MultiPartParser()],
        )

        throttle = AuthPhoneRateThrottle()
        self.assertEqual(
            throttle.get_cache_key(first_request, None),
            throttle.get_cache_key(second_request, None),
        )


@override_settings(AUTH_OTP_DELIVERY_BACKEND="apps.accounts.tests.RecordingOtpBackend")
class AuthenticationApiTests(APITestCase):
    def setUp(self):
        self.user_model = get_user_model()
        RecordingOtpBackend.messages.clear()
        cache.clear()

    def test_register_creates_inactive_user_with_otp(self):
        response = self.client.post(
            reverse("register"),
            {
                "phone": "+201000000001",
                "email": "user@example.com",
                "full_name": "Wasla User",
                "password": "NileBridgePass123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["status"], status.HTTP_201_CREATED)
        self.assertEqual(response.data["errors"], {})
        self.assertIsNone(response.data["pagination"])

        user = self.user_model.objects.get(phone="+201000000001")
        self.assertFalse(user.is_active)
        self.assertIsNotNone(user.otp)
        self.assertIsNotNone(user.otp_expires_at)
        self.assertEqual(user.otp_purpose, "register")
        delivered_otp = RecordingOtpBackend.messages[0]["otp"]
        self.assertNotEqual(delivered_otp, "123456")
        self.assertNotEqual(user.otp, delivered_otp)
        self.assertTrue(check_password(delivered_otp, user.otp))

    def test_verify_register_otp_activates_user_and_returns_tokens(self):
        user = self.user_model.objects.create_user(
            phone="+201000000002",
            email="verify@example.com",
            full_name="Verify User",
            password="NileBridgePass123!",
            is_active=False,
        )
        user.otp = make_password("123456")
        user.otp_purpose = "register"
        user.otp_expires_at = timezone.now() + timedelta(minutes=10)
        user.save(update_fields=["otp", "otp_purpose", "otp_expires_at"])

        response = self.client.post(
            reverse("verify_otp"),
            {
                "phone": user.phone,
                "otp": "123456",
                "action": "register",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data["data"])
        self.assertIn("refresh", response.data["data"])

        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertIsNone(user.otp)
        self.assertIsNone(user.otp_expires_at)

    def test_refresh_token_returns_rotated_session_tokens(self):
        user = self.user_model.objects.create_user(
            phone="+201000000020",
            email="refresh@example.com",
            full_name="Refresh User",
            password="NileBridgePass123!",
            is_active=True,
        )
        refresh = create_refresh_token(user)

        response = self.client.post(
            reverse("token_refresh"),
            {"refresh": str(refresh)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data["data"])
        self.assertIn("refresh", response.data["data"])

        reused_response = self.client.post(
            reverse("token_refresh"),
            {"refresh": str(refresh)},
            format="json",
        )
        self.assertEqual(reused_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_rejects_token_after_password_change(self):
        user = self.user_model.objects.create_user(
            phone="+201000000021",
            email="revoked-refresh@example.com",
            full_name="Revoked Refresh User",
            password="NileBridgePass123!",
            is_active=True,
        )
        refresh = create_refresh_token(user)
        self.client.post(
            reverse("change_password"),
            {
                "old_password": "NileBridgePass123!",
                "new_password": "NewNileBridgePass123!",
                "confirm_password": "NewNileBridgePass123!",
            },
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}",
            format="json",
        )

        response = self.client.post(
            reverse("token_refresh"),
            {"refresh": str(refresh)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_expired_otp_is_rejected_and_cleared(self):
        user = self.user_model.objects.create_user(
            phone="+201000000003",
            email="expired@example.com",
            full_name="Expired User",
            password="NileBridgePass123!",
            is_active=False,
        )
        user.otp = make_password("123456")
        user.otp_purpose = "register"
        user.otp_expires_at = timezone.now() - timedelta(minutes=1)
        user.save(update_fields=["otp", "otp_purpose", "otp_expires_at"])

        response = self.client.post(
            reverse("verify_otp"),
            {
                "phone": user.phone,
                "otp": "123456",
                "action": "register",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["status"], status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["message"], "Validation error")
        self.assertIn("otp", response.data["errors"])

        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertIsNone(user.otp)
        self.assertIsNone(user.otp_expires_at)

    def test_send_otp_does_not_reveal_whether_phone_exists(self):
        self.user_model.objects.create_user(
            phone="+201000000020",
            email="known@example.com",
            full_name="Known User",
            password="NileBridgePass123!",
            is_active=True,
        )

        known_response = self.client.post(
            reverse("send_otp"),
            {"phone": "+201000000020"},
            format="json",
        )
        unknown_response = self.client.post(
            reverse("send_otp"),
            {"phone": "+201000000099"},
            format="json",
        )

        self.assertEqual(known_response.status_code, status.HTTP_200_OK)
        self.assertEqual(unknown_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            known_response.data["message"], unknown_response.data["message"]
        )
        self.assertEqual(known_response.data["data"], unknown_response.data["data"])

    def test_send_otp_hides_inactive_account_status(self):
        self.user_model.objects.create_user(
            phone="+201000000098",
            email="inactive@example.com",
            full_name="Inactive User",
            password="NileBridgePass123!",
            is_active=False,
        )

        inactive_response = self.client.post(
            reverse("send_otp"),
            {"phone": "+201000000098"},
            format="json",
        )
        unknown_response = self.client.post(
            reverse("send_otp"),
            {"phone": "+201000000099"},
            format="json",
        )

        self.assertEqual(inactive_response.status_code, status.HTTP_200_OK)
        self.assertEqual(inactive_response.status_code, unknown_response.status_code)
        self.assertEqual(
            inactive_response.data["message"], unknown_response.data["message"]
        )
        self.assertEqual(inactive_response.data["data"], unknown_response.data["data"])

    def test_reset_otp_returns_scoped_token_and_invalidates_old_access_token(self):
        user = self.user_model.objects.create_user(
            phone="+201000000021",
            email="reset@example.com",
            full_name="Reset User",
            password="NileBridgePass123!",
            is_active=True,
        )
        old_refresh = RefreshToken.for_user(user)

        send_response = self.client.post(
            reverse("send_otp"),
            {"phone": user.phone},
            format="json",
        )
        self.assertEqual(send_response.status_code, status.HTTP_200_OK)
        delivered_otp = RecordingOtpBackend.messages[0]["otp"]

        verify_response = self.client.post(
            reverse("verify_otp"),
            {
                "phone": user.phone,
                "otp": delivered_otp,
                "action": "reset-password",
            },
            format="json",
        )

        self.assertEqual(verify_response.status_code, status.HTTP_200_OK)
        self.assertIn("reset_token", verify_response.data["data"])
        self.assertNotIn("access", verify_response.data["data"])
        self.assertNotIn("refresh", verify_response.data["data"])

        reset_response = self.client.post(
            reverse("reset_password"),
            {
                "reset_token": verify_response.data["data"]["reset_token"],
                "password": "NewStrongPass123!",
                "confirm_password": "NewStrongPass123!",
            },
            format="json",
        )

        self.assertEqual(reset_response.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertTrue(user.check_password("NewStrongPass123!"))

        profile_response = self.client.get(
            reverse("profile"),
            HTTP_AUTHORIZATION=f"Bearer {old_refresh.access_token}",
        )
        self.assertEqual(profile_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_uses_same_error_for_unknown_phone_and_wrong_password(self):
        self.user_model.objects.create_user(
            phone="+201000000022",
            email="login@example.com",
            full_name="Login User",
            password="NileBridgePass123!",
            is_active=True,
        )
        self.user_model.objects.create_user(
            phone="+201000000025",
            email="inactive-login@example.com",
            full_name="Inactive Login User",
            password="NileBridgePass123!",
            is_active=False,
        )

        unknown_response = self.client.post(
            reverse("login"),
            {"phone": "+201000000099", "password": "WrongPass123!"},
            format="json",
        )
        wrong_password_response = self.client.post(
            reverse("login"),
            {"phone": "+201000000022", "password": "WrongPass123!"},
            format="json",
        )
        inactive_response = self.client.post(
            reverse("login"),
            {"phone": "+201000000025", "password": "NileBridgePass123!"},
            format="json",
        )

        self.assertEqual(unknown_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            unknown_response.data["errors"],
            wrong_password_response.data["errors"],
        )
        self.assertEqual(
            unknown_response.data["errors"],
            inactive_response.data["errors"],
        )

    @patch("apps.accounts.serializers.User.set_password")
    def test_login_hashes_password_for_unknown_phone(self, mocked_set_password):
        response = self.client.post(
            reverse("login"),
            {"phone": "+201000000099", "password": "WrongPass123!"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        mocked_set_password.assert_called_once_with("WrongPass123!")

    def test_logout_rejects_refresh_token_owned_by_another_user(self):
        user = self.user_model.objects.create_user(
            phone="+201000000023",
            email="logout@example.com",
            full_name="Logout User",
            password="NileBridgePass123!",
            is_active=True,
        )
        other_user = self.user_model.objects.create_user(
            phone="+201000000024",
            email="other-logout@example.com",
            full_name="Other Logout User",
            password="NileBridgePass123!",
            is_active=True,
        )
        access = RefreshToken.for_user(user).access_token
        other_refresh = RefreshToken.for_user(other_user)

        response = self.client.post(
            reverse("logout"),
            {"refresh": str(other_refresh)},
            HTTP_AUTHORIZATION=f"Bearer {access}",
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("refresh", response.data["errors"])

    def test_logout_returns_flat_error_for_invalid_refresh_token(self):
        user = self.user_model.objects.create_user(
            phone="+201000000027",
            email="invalid-logout@example.com",
            full_name="Invalid Logout User",
            password="NileBridgePass123!",
            is_active=True,
        )
        access = RefreshToken.for_user(user).access_token

        response = self.client.post(
            reverse("logout"),
            {"refresh": "invalid"},
            HTTP_AUTHORIZATION=f"Bearer {access}",
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["errors"],
            {"refresh": "Invalid refresh token"},
        )

    def test_login_is_throttled_by_phone_across_source_ips(self):
        self.user_model.objects.create_user(
            phone="+201000000026",
            email="throttled-login@example.com",
            full_name="Throttled Login User",
            password="NileBridgePass123!",
            is_active=True,
        )

        responses = [
            self.client.post(
                reverse("login"),
                {"phone": "+201000000026", "password": "WrongPass123!"},
                REMOTE_ADDR=f"192.0.2.{index}",
                format="json",
            )
            for index in range(1, 7)
        ]

        self.assertTrue(
            all(
                response.status_code == status.HTTP_400_BAD_REQUEST
                for response in responses[:5]
            )
        )
        self.assertEqual(responses[5].status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_reset_password_token_cannot_target_another_user(self):
        user = self.user_model.objects.create_user(
            phone="+201000000004",
            email="owner@example.com",
            full_name="Owner User",
            password="NileBridgePass123!",
            is_active=True,
        )
        other_user = self.user_model.objects.create_user(
            phone="+201000000005",
            email="other@example.com",
            full_name="Other User",
            password="NileBridgePass123!",
            is_active=True,
        )
        reset_token = create_password_reset_token(user)

        response = self.client.post(
            reverse("reset_password"),
            {
                "reset_token": f"{reset_token}tampered",
                "password": "NewStrongPass123!",
                "confirm_password": "NewStrongPass123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["status"], status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["message"], "Validation error")
        self.assertIn("reset_token", response.data["errors"])

        user.refresh_from_db()
        other_user.refresh_from_db()
        self.assertTrue(user.check_password("NileBridgePass123!"))
        self.assertTrue(other_user.check_password("NileBridgePass123!"))

    def test_change_password_accepts_post(self):
        user = self.user_model.objects.create_user(
            phone="+201000000006",
            email="change@example.com",
            full_name="Change User",
            password="NileBridgePass123!",
            is_active=True,
        )
        token = RefreshToken.for_user(user)

        response = self.client.post(
            reverse("change_password"),
            {
                "old_password": "NileBridgePass123!",
                "new_password": "NewStrongPass123!",
                "confirm_password": "NewStrongPass123!",
            },
            HTTP_AUTHORIZATION=f"Bearer {token.access_token}",
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        user.refresh_from_db()
        self.assertTrue(user.check_password("NewStrongPass123!"))

    def test_phone_numbers_are_normalized_for_registration_and_login(self):
        register_response = self.client.post(
            reverse("register"),
            {
                "phone": "0020 100-000-0090",
                "email": "normalized@example.com",
                "full_name": "Normalized User",
                "password": "NileBridgePass123!",
            },
            format="json",
        )

        self.assertEqual(register_response.status_code, status.HTTP_201_CREATED)
        user = self.user_model.objects.get(email="normalized@example.com")
        self.assertEqual(user.phone, "+201000000090")

        user.is_active = True
        user.save(update_fields=["is_active"])
        login_response = self.client.post(
            reverse("login"),
            {"phone": "00 20 (100) 000-0090", "password": "NileBridgePass123!"},
            format="json",
        )
        self.assertEqual(login_response.status_code, status.HTTP_200_OK)

    @override_settings(AUTH_OTP_RESEND_SECONDS=60)
    def test_otp_resend_enforces_cooldown(self):
        user = self.user_model.objects.create_user(
            phone="+201000000091",
            email="cooldown@example.com",
            full_name="Cooldown User",
            password="NileBridgePass123!",
            is_active=True,
        )

        first = self.client.post(
            reverse("send_otp"), {"phone": user.phone}, format="json"
        )
        second = self.client.post(
            reverse("send_otp"), {"phone": user.phone}, format="json"
        )

        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    @override_settings(AUTH_OTP_MAX_ATTEMPTS=5)
    def test_otp_is_cleared_after_maximum_failed_attempts(self):
        user = self.user_model.objects.create_user(
            phone="+201000000092",
            email="attempts@example.com",
            full_name="Attempts User",
            password="NileBridgePass123!",
            is_active=False,
        )
        user.otp = make_password("123456")
        user.otp_purpose = "register"
        user.otp_expires_at = timezone.now() + timedelta(minutes=5)
        user.save(update_fields=["otp", "otp_purpose", "otp_expires_at"])

        for _ in range(5):
            response = self.client.post(
                reverse("verify_otp"),
                {"phone": user.phone, "otp": "000000", "action": "register"},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        user.refresh_from_db()
        self.assertIsNone(user.otp)
        self.assertEqual(user.otp_attempts, 0)

    def test_delete_account_deactivates_and_preserves_user_record(self):
        user = self.user_model.objects.create_user(
            phone="+201000000093",
            email="delete@example.com",
            full_name="Delete User",
            password="NileBridgePass123!",
            is_active=True,
        )
        token = RefreshToken.for_user(user)

        response = self.client.post(
            reverse("delete-account"),
            {"password": "NileBridgePass123!"},
            HTTP_AUTHORIZATION=f"Bearer {token.access_token}",
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertFalse(user.has_usable_password())

    def test_user_management_api_requires_model_permissions(self):
        staff = self.user_model.objects.create_user(
            phone="+201000000094",
            email="limited-user-staff@example.com",
            full_name="Limited User Staff",
            password="NileBridgePass123!",
            is_active=True,
            is_staff=True,
        )
        token = RefreshToken.for_user(staff)

        denied = self.client.get(
            reverse("users-list"),
            HTTP_AUTHORIZATION=f"Bearer {token.access_token}",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        staff.user_permissions.add(
            Permission.objects.get(
                codename="view_user",
                content_type__app_label="accounts",
            )
        )
        allowed = self.client.get(
            reverse("users-list"),
            HTTP_AUTHORIZATION=f"Bearer {token.access_token}",
        )
        self.assertEqual(allowed.status_code, status.HTTP_200_OK)

    def test_user_management_api_does_not_hard_delete_accounts(self):
        admin = self.user_model.objects.create_superuser(
            phone="+201000000095",
            email="api-admin@example.com",
            full_name="API Admin",
            password="NileBridgePass123!",
        )
        target = self.user_model.objects.create_user(
            phone="+201000000096",
            email="preserved-user@example.com",
            full_name="Preserved User",
            password="NileBridgePass123!",
            is_active=True,
        )
        token = RefreshToken.for_user(admin)

        response = self.client.delete(
            reverse("users-detail", args=[target.pk]),
            HTTP_AUTHORIZATION=f"Bearer {token.access_token}",
        )

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertTrue(self.user_model.objects.filter(pk=target.pk).exists())


class GuestUserApiTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_create_guest_user_returns_session_key(self):
        response = self.client.post(reverse("guest-users"), {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(GuestUser.objects.count(), 1)
        self.assertEqual(
            response.data["data"]["session_key"],
            GuestUser.objects.get().session_key,
        )
        self.assertGreater(GuestUser.objects.get().expires_at, timezone.now())
        self.assertEqual(
            response.data["data"]["expires_at"],
            GuestUser.objects.get().expires_at.isoformat().replace("+00:00", "Z"),
        )
        self.assertEqual(response.data["errors"], {})
        self.assertIsNone(response.data["pagination"])

    def test_create_guest_user_removes_expired_sessions(self):
        expired_guest = GuestUser.objects.create(
            session_key="expired-guest-session",
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        response = self.client.post(reverse("guest-users"), {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(GuestUser.objects.filter(pk=expired_guest.pk).exists())

    @patch.object(
        GuestUserRateThrottle,
        "THROTTLE_RATES",
        {"guest_user": "2/hour"},
    )
    def test_create_guest_user_is_rate_limited(self):
        responses = [
            self.client.post(
                reverse("guest-users"),
                {},
                REMOTE_ADDR="192.0.2.10",
                format="json",
            )
            for _ in range(3)
        ]

        self.assertEqual(responses[0].status_code, status.HTTP_201_CREATED)
        self.assertEqual(responses[1].status_code, status.HTTP_201_CREATED)
        self.assertEqual(responses[2].status_code, status.HTTP_429_TOO_MANY_REQUESTS)


class AddressApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            phone="01000000001",
            email="address-owner@example.com",
            full_name="Address Owner",
            password="pass12345",
            is_active=True,
        )
        self.other_user = get_user_model().objects.create_user(
            phone="01000000002",
            email="address-other@example.com",
            full_name="Other Customer",
            password="pass12345",
            is_active=True,
        )
        self.area = DeliveryArea.objects.create(name="Cairo", delivery_fee="25.00")
        self.address = Address.objects.create(
            user=self.user,
            recipient_name="Address Owner",
            phone=self.user.phone,
            area=self.area,
            address_line="1 Main Street",
            is_default=True,
        )

    def authenticate(self, user=None):
        self.client.force_authenticate(user=user or self.user)

    def test_addresses_are_owner_scoped_and_keep_one_default(self):
        self.authenticate()
        response = self.client.post(
            reverse("addresses-list"),
            {
                "recipient_name": "Second",
                "phone": "01000000003",
                "area_id": self.area.pk,
                "address_line": "2 Main Street",
                "is_default": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.address.refresh_from_db()
        self.assertFalse(self.address.is_default)
        self.authenticate(self.other_user)
        detail = self.client.get(reverse("addresses-detail", args=[self.address.pk]))
        self.assertEqual(detail.status_code, status.HTTP_404_NOT_FOUND)

    def test_address_model_form_normalizes_and_validates_phone(self):
        from django.forms import modelform_factory

        address = Address(
            user=self.user,
            recipient_name="Customer",
            phone="bad-number",
            area=self.area,
            address_line="Street",
        )
        form_class = modelform_factory(Address, fields=["phone"])
        form = form_class({"phone": "bad-number"}, instance=address)
        self.assertFalse(form.is_valid())
        form = form_class({"phone": "00 20 (100) 000-0090"}, instance=address)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.instance.phone, "+201000000090")

    def test_address_phone_is_normalized_and_validated(self):
        self.authenticate()
        payload = {
            "recipient_name": "Second",
            "phone": "0020 (100) 000-0003",
            "area_id": self.area.pk,
            "address_line": "2 Main Street",
        }
        response = self.client.post(reverse("addresses-list"), payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["data"]["phone"], "+201000000003")

        payload["phone"] = "invalid-phone"
        response = self.client.post(reverse("addresses-list"), payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response = self.client.patch(
            reverse("addresses-detail", args=[self.address.pk]),
            {"phone": "invalid-phone"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.address.refresh_from_db()
        self.assertEqual(self.address.phone, self.user.phone)

    def test_default_address_cannot_be_unset_without_selecting_another(self):
        self.authenticate()

        response = self.client.patch(
            reverse("addresses-detail", args=[self.address.pk]),
            {"is_default": False},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.address.refresh_from_db()
        self.assertTrue(self.address.is_default)

    def test_address_with_checkout_quote_cannot_be_deleted(self):
        CheckoutQuote.objects.create(
            user=self.user,
            address=self.address,
            cart_version=1,
            items_snapshot=[],
            address_snapshot={},
            subtotal="0.00",
            delivery_fee="25.00",
            total="25.00",
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        self.authenticate()

        response = self.client.delete(
            reverse("addresses-detail", args=[self.address.pk])
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("address", response.data["errors"])
        self.assertTrue(Address.objects.filter(pk=self.address.pk).exists())


class HeaderTokenAuthenticationTests(APITestCase):
    def test_drf_request_user_can_be_guest_user(self):
        guest_user = GuestUser.objects.create(session_key="guest-session")

        class UserEchoView(APIView):
            def get(self, request):
                return Response(
                    {
                        "user_id": request.user.id,
                        "is_anonymous": request.user.is_anonymous,
                    }
                )

        request = APIRequestFactory().get(
            "/",
            HTTP_X_GUEST_TOKEN=guest_user.session_key,
        )
        response = UserEchoView.as_view()(request)

        self.assertEqual(response.data["user_id"], guest_user.id)
        self.assertTrue(response.data["is_anonymous"])

    def test_expired_guest_token_is_rejected(self):
        guest_user = GuestUser.objects.create(
            session_key="expired-guest-session",
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        class UserEchoView(APIView):
            def get(self, request):
                return Response({"user_id": request.user.id})

        request = APIRequestFactory().get(
            "/",
            HTTP_X_GUEST_TOKEN=guest_user.session_key,
        )
        response = UserEchoView.as_view()(request)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


@override_settings(AUTH_OTP_DELIVERY_BACKEND="apps.accounts.tests.RecordingOtpBackend")
class AccountAlignmentApiTests(APITestCase):
    def setUp(self):
        self.user_model = get_user_model()
        RecordingOtpBackend.messages.clear()
        cache.clear()

    def test_login_accepts_email_case_insensitively(self):
        user = self.user_model.objects.create_user(
            phone="+201000000301",
            email="case@example.com",
            full_name="Case User",
            password="NileBridgePass123!",
            is_active=True,
        )

        response = self.client.post(
            reverse("login"),
            {"email": "CASE@EXAMPLE.COM", "password": "NileBridgePass123!"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["data"]["user"]["id"], user.pk)

    def test_login_requires_phone_or_email(self):
        response = self.client.post(
            reverse("login"),
            {"password": "NileBridgePass123!"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_registration_without_email_and_profile_marketing_fields(self):
        register = self.client.post(
            reverse("register"),
            {
                "phone": "+201000000302",
                "full_name": "No Email User",
                "password": "NileBridgePass123!",
            },
            format="json",
        )

        self.assertEqual(register.status_code, status.HTTP_201_CREATED)
        user = self.user_model.objects.get(phone="+201000000302")
        self.assertIsNone(user.email)
        self.assertFalse(user.marketing_email)
        self.assertFalse(user.marketing_whatsapp)

        user.is_active = True
        user.save(update_fields=["is_active"])
        self.client.force_authenticate(user=user)
        profile = self.client.patch(
            reverse("profile"),
            {
                "email": "Profile@Example.com",
                "marketing_email": True,
                "marketing_whatsapp": True,
            },
            format="json",
        )

        self.assertEqual(profile.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual(user.email, "profile@example.com")
        self.assertTrue(user.marketing_email)
        self.assertTrue(user.marketing_whatsapp)

        clear = self.client.patch(
            reverse("profile"),
            {"email": "", "marketing_email": False},
            format="json",
        )

        self.assertEqual(clear.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertIsNone(user.email)
        self.assertFalse(user.marketing_email)

    def test_email_otp_backend_reports_unavailable_without_email_address(self):
        user = SimpleNamespace(email="")

        with self.assertRaises(OtpDeliveryUnavailable):
            EmailOtpDeliveryBackend().send(user, "123456")

    def test_duplicate_registration_error_does_not_reveal_account_status(self):
        self.user_model.objects.create_user(
            phone="+201000000310",
            email="inactive-dup@example.com",
            full_name="Inactive Duplicate",
            password="NileBridgePass123!",
            is_active=False,
        )
        self.user_model.objects.create_user(
            phone="+201000000311",
            email="active-dup@example.com",
            full_name="Active Duplicate",
            password="NileBridgePass123!",
            is_active=True,
        )

        responses = [
            self.client.post(
                reverse("register"),
                {
                    "phone": phone,
                    "email": f"new-{phone}@example.com",
                    "full_name": "Duplicate User",
                    "password": "NileBridgePass123!",
                },
                format="json",
            )
            for phone in ("+201000000310", "+201000000311")
        ]

        for response in responses:
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(
                response.data["errors"], {"phone": "Phone number already exists"}
            )

    def test_profile_update_rejects_phone_and_password_changes(self):
        user = self.user_model.objects.create_user(
            phone="+201000000312",
            email="immutable@example.com",
            full_name="Immutable User",
            password="NileBridgePass123!",
            is_active=True,
        )
        self.client.force_authenticate(user=user)

        phone_response = self.client.patch(
            reverse("profile"), {"phone": "+201000000313"}, format="json"
        )
        password_response = self.client.patch(
            reverse("profile"),
            {"password": "AnotherNileBridgePass123!"},
            format="json",
        )

        self.assertEqual(phone_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("phone", phone_response.data["errors"])
        self.assertEqual(password_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", password_response.data["errors"])
        user.refresh_from_db()
        self.assertEqual(user.phone, "+201000000312")
        self.assertTrue(user.check_password("NileBridgePass123!"))

    def test_non_superuser_admin_fieldsets_hide_permission_fields(self):
        from django.contrib import admin

        from apps.accounts.admin import UserAdmin

        staff = self.user_model.objects.create_user(
            phone="+201000000314",
            email="staff-admin@example.com",
            full_name="Staff Admin",
            password="NileBridgePass123!",
            is_active=True,
            is_staff=True,
        )
        target = self.user_model.objects.create_user(
            phone="+201000000315",
            email="target@example.com",
            full_name="Target User",
            password="NileBridgePass123!",
            is_active=True,
        )
        admin_instance = UserAdmin(self.user_model, admin.site)
        request = RequestFactory().get("/admin/accounts/user/")
        request.user = staff

        change_fields = {
            field
            for _, options in admin_instance.get_fieldsets(request, obj=target)
            for field in options.get("fields", ())
        }
        add_fields = {
            field
            for _, options in admin_instance.get_fieldsets(request, obj=None)
            for field in options.get("fields", ())
        }

        self.assertTrue(change_fields.isdisjoint(admin_instance.permission_fields))
        self.assertTrue(add_fields.isdisjoint(admin_instance.permission_fields))

        request.user = self.user_model.objects.create_superuser(
            phone="+201000000316",
            email="superadmin@example.com",
            full_name="Super Admin",
            password="NileBridgePass123!",
        )
        superuser_fields = {
            field
            for _, options in admin_instance.get_fieldsets(request, obj=target)
            for field in options.get("fields", ())
        }
        self.assertTrue(admin_instance.permission_fields.issubset(superuser_fields))


class UserProfileImageApiTests(APITestCase):
    def setUp(self):
        self.media_dir = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=self.media_dir))
        self.user = get_user_model().objects.create_user(
            phone="+201000000401", full_name="Photo User", is_active=True
        )
        self.client.force_authenticate(user=self.user)

    @staticmethod
    def image(name="profile.png", size=(32, 32)):
        data = BytesIO()
        Image.new("RGB", size, "blue").save(data, format="PNG")
        return SimpleUploadedFile(name, data.getvalue(), content_type="image/png")

    def upload(self, image):
        return self.client.patch(
            reverse("profile"), {"image": image}, format="multipart"
        )

    def test_profile_returns_null_when_no_image_is_set(self):
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["data"]["image"])

    def test_user_can_upload_replace_and_clear_profile_image(self):
        response = self.upload(self.image())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        old_name = self.user.image.name
        storage = self.user.image.storage
        self.assertTrue(storage.exists(old_name))
        self.assertNotIn("profile.png", old_name)
        self.assertEqual(
            response.data["data"]["image"], f"http://testserver/media/{old_name}"
        )
        detail = self.client.get(reverse("profile"))
        self.assertEqual(detail.data["data"]["image"], response.data["data"]["image"])

        with self.captureOnCommitCallbacks(execute=True):
            replacement = self.upload(self.image("another.png"))
        self.assertEqual(replacement.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        new_name = self.user.image.name
        self.assertNotEqual(new_name, old_name)
        self.assertFalse(storage.exists(old_name))
        self.assertTrue(storage.exists(new_name))

        with self.captureOnCommitCallbacks(execute=True):
            cleared = self.client.patch(
                reverse("profile"), {"image": None}, format="json"
            )
        self.assertEqual(cleared.status_code, status.HTTP_200_OK)
        self.assertIsNone(cleared.data["data"]["image"])
        self.user.refresh_from_db()
        self.assertFalse(self.user.image)
        self.assertFalse(storage.exists(new_name))

    def test_invalid_profile_images_are_rejected(self):
        invalid = (
            SimpleUploadedFile("bad.png", b"not an image", content_type="image/png"),
            self.image("wrong.jpg"),
            self.image("bad.svg"),
            self.image(size=(4097, 1)),
        )
        for image in invalid:
            with self.subTest(name=image.name):
                response = self.upload(image)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn("image", response.data["errors"])
        self.user.refresh_from_db()
        self.assertFalse(self.user.image)

    def test_oversized_profile_image_is_rejected(self):
        image = self.image()
        data = image.read() + b"\0" * (5 * 1024 * 1024)
        response = self.upload(SimpleUploadedFile("large.png", data, "image/png"))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("image", response.data["errors"])

    def test_guest_cannot_upload_profile_image(self):
        self.client.force_authenticate(user=None)
        guest = GuestUser.objects.create(session_key="photo-guest")
        response = self.client.patch(
            reverse("profile"), {"image": self.image()}, format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        response = self.client.patch(
            reverse("profile"),
            {"image": self.image()},
            format="multipart",
            HTTP_X_GUEST_TOKEN=guest.session_key,
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
