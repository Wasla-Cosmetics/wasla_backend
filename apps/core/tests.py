import ast
import os
import re
import subprocess
import sys
from datetime import timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth.models import Permission
from django.core.management import CommandError, call_command
from django.db import OperationalError
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import GuestUser, User
from apps.accounts.tokens import create_refresh_token
from apps.catalog.models import (
    Ad,
    Brand,
    Category,
    Product,
    ProductImage,
    ProductReview,
    Store,
)
from apps.core.admin_dashboard import dashboard_callback
from apps.core.management.commands.seed_catalog import (
    catalog_rows as build_catalog_rows,
)
from apps.core.management.commands.seed_catalog import (
    download_image,
)
from apps.core.models import (
    ApiThrottleCacheEntry,
    AuditLog,
    AuditLogMixin,
    ContactMessage,
    NewsletterSubscriber,
)
from apps.core.signals import ensure_default_media
from apps.orders.models import Cart, CartItem, CartOperation
from project.exception_handler import flatten_errors


class AuditLogTests(TestCase):
    def test_all_wasla_domain_models_opt_into_auditing(self):
        excluded_models = {AuditLog, ApiThrottleCacheEntry}
        domain_models = [
            model
            for model in apps.get_models()
            if model._meta.app_label in {"accounts", "catalog", "orders"}
            and model not in excluded_models
        ]

        self.assertTrue(domain_models)
        self.assertTrue(
            all(issubclass(model, AuditLogMixin) for model in domain_models)
        )

    def test_create_update_and_delete_are_logged_with_snapshots(self):
        ad = Ad.objects.create(title="Launch", is_published=True)

        create_log = AuditLog.objects.get(
            model_label="catalog.ad", object_id=str(ad.pk), action="create"
        )
        self.assertEqual(create_log.snapshot["title"], "Launch")

        ad.title = "Updated launch"
        ad.save()

        update_log = AuditLog.objects.get(
            model_label="catalog.ad", object_id=str(ad.pk), action="update"
        )
        self.assertEqual(update_log.changes["title"]["from"], "Launch")
        self.assertEqual(update_log.changes["title"]["to"], "Updated launch")

        ad_id = ad.pk
        ad.delete()

        delete_log = AuditLog.objects.get(
            model_label="catalog.ad", object_id=str(ad_id), action="delete"
        )
        self.assertEqual(delete_log.snapshot["title"], "Updated launch")
        self.assertIsNone(delete_log.content_object)

    def test_sensitive_fields_are_redacted(self):
        user = User.objects.create_user(
            phone="01000009999",
            email="audit@example.com",
            full_name="Audit User",
            password="PrivatePassword123!",
            otp="123456",
        )

        log = AuditLog.objects.get(
            model_label="accounts.user",
            object_id=str(user.pk),
            action="create",
        )
        self.assertEqual(log.snapshot["password"], "[REDACTED]")
        self.assertEqual(log.snapshot["otp"], "[REDACTED]")
        self.assertNotIn("123456", str(log.snapshot))

    def test_update_fields_logs_only_values_written_to_the_database(self):
        ad = Ad.objects.create(title="Original", subtitle="Before")
        ad.title = "Not persisted"
        ad.subtitle = "After"

        ad.save(update_fields=["subtitle"])

        log = AuditLog.objects.filter(
            model_label="catalog.ad", object_id=str(ad.pk), action="update"
        ).latest("created_at")
        self.assertEqual(log.snapshot["title"], "Original")
        self.assertEqual(set(log.changes), {"subtitle"})
        self.assertEqual(log.changes["subtitle"], {"from": "Before", "to": "After"})

    def test_authenticated_request_is_recorded_as_actor(self):
        user = User.objects.create_user(
            phone="01000008888",
            email="actor@example.com",
            full_name="Original Name",
            password="PrivatePassword123!",
            is_active=True,
        )
        client = APIClient()
        client.force_authenticate(user=user)

        response = client.patch(
            reverse("profile"), {"full_name": "Updated Name"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        log = AuditLog.objects.filter(
            model_label="accounts.user",
            object_id=str(user.pk),
            action="update",
        ).latest("created_at")
        self.assertEqual(log.actor, user)

    def test_jwt_authenticated_request_is_recorded_as_actor(self):
        user = User.objects.create_user(
            phone="01000008889",
            email="jwt-actor@example.com",
            full_name="Original Name",
            password="PrivatePassword123!",
            is_active=True,
        )
        token = create_refresh_token(user)
        client = APIClient()

        response = client.patch(
            reverse("profile"),
            {"full_name": "JWT Updated Name"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {token.access_token}",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        log = AuditLog.objects.filter(
            model_label="accounts.user",
            object_id=str(user.pk),
            action="update",
        ).latest("created_at")
        self.assertEqual(log.actor, user)

    def test_ephemeral_cart_and_guest_models_are_not_audited(self):
        guest = GuestUser.objects.create(session_key="audit-guest")
        cart = Cart.objects.create(guest=guest)
        brand = Brand.objects.create(title="Audit Brand")
        store = Store.objects.create(title="Audit Store")
        category = Category.objects.create(title="Audit Category")
        product = Product.objects.create(
            store=store,
            category=category,
            brand=brand,
            title="Audit Product",
            default_price="10.00",
        )
        CartItem.objects.create(cart=cart, product=product, quantity=1)
        CartOperation.objects.create(cart=cart, key="audit-op", request_hash="hash")

        ephemeral_labels = {
            "accounts.guestuser",
            "orders.cart",
            "orders.cartitem",
            "orders.cartoperation",
        }
        audited_labels = set(
            AuditLog.objects.filter(model_label__in=ephemeral_labels).values_list(
                "model_label", flat=True
            )
        )

        self.assertEqual(audited_labels, set())


class FlattenErrorsTests(SimpleTestCase):
    def test_flattens_validation_errors_without_dropping_messages(self):
        self.assertEqual(
            flatten_errors({"non_field_errors": ["First error", "Second error"]}),
            {"non_field_errors": "First error Second error"},
        )
        self.assertEqual(
            flatten_errors({"field": ["Single error"]}),
            {"field": "Single error"},
        )
        self.assertEqual(
            flatten_errors({"field": ["One", "Two"]}), {"field": "One Two"}
        )


class SeedCatalogCommandTests(TestCase):
    sample_rows = build_catalog_rows()[:6]

    def run_seed_command(self, output=None, env="local", password=None):
        output = output or StringIO()
        with (
            patch.dict(os.environ, {"ENV": env}),
            patch(
                "apps.core.management.commands.seed_catalog.catalog_rows",
                return_value=self.sample_rows,
            ),
        ):
            if password is None:
                call_command("seed_catalog", "--no-images", stdout=output)
            else:
                call_command(
                    "seed_catalog",
                    "--no-images",
                    password=password,
                    stdout=output,
                )
        return output

    def test_seeds_all_domain_models_with_valid_relationships(self):
        output = StringIO()

        with patch.dict(os.environ, {"ENV": "local"}):
            call_command("seed_catalog", "--no-images", stdout=output)

        self.assertEqual(User.objects.count(), 3)
        self.assertEqual(GuestUser.objects.count(), 1)
        self.assertEqual(Ad.objects.count(), 5)
        self.assertEqual(Brand.objects.count(), 31)
        self.assertEqual(Store.objects.count(), 1)
        self.assertEqual(Category.objects.count(), 21)
        self.assertEqual(Category.objects.filter(parent__isnull=True).count(), 5)
        self.assertEqual(Product.objects.count(), 144)
        self.assertEqual(ProductImage.objects.count(), 0)
        self.assertEqual(ProductReview.objects.count(), 158)
        self.assertTrue(User.objects.filter(is_superuser=True, is_staff=True).exists())
        self.assertTrue(Category.objects.filter(parent__isnull=False).exists())
        self.assertFalse(Product.objects.filter(store__isnull=True).exists())
        self.assertFalse(Product.objects.filter(brand__isnull=True).exists())
        self.assertFalse(Product.objects.filter(category__isnull=True).exists())
        self.assertTrue(Product.objects.filter(compare_at_price__isnull=False).exists())
        self.assertFalse(Product.objects.filter(title_en__isnull=True).exists())
        self.assertFalse(Product.objects.filter(title_ar__isnull=True).exists())
        self.assertFalse(Product.objects.filter(description_en__isnull=True).exists())
        self.assertFalse(Product.objects.filter(description_ar__isnull=True).exists())
        self.assertFalse(Product.objects.filter(barcode__isnull=True).exists())
        self.assertFalse(
            Product.objects.filter(category__parent__isnull=True).exists(),
            "Products belong to subcategories, not to top-level categories.",
        )
        self.assertEqual(
            set(ProductReview.objects.values_list("user__phone", flat=True)),
            {"+201000000002", "+201000000003"},
        )
        self.assertIn("Catalog ready: 144 products", output.getvalue())

    def test_is_idempotent(self):
        self.run_seed_command(env="development")
        first_counts = self._domain_model_counts()
        output = self.run_seed_command(env="development")

        self.assertEqual(self._domain_model_counts(), first_counts)
        self.assertIn("0 new demo reviews", output.getvalue())

    def test_refreshes_expired_seed_guest_session(self):
        guest = GuestUser.objects.create(
            session_key="seed-guest-session",
            expires_at=timezone.now() - timedelta(days=1),
        )

        self.run_seed_command()

        guest.refresh_from_db()
        self.assertGreater(guest.expires_at, timezone.now())

    def test_does_not_write_custom_password_to_command_output(self):
        output = StringIO()
        custom_password = "PrivateSeedPassword123!"

        self.run_seed_command(output=output, password=custom_password)

        self.assertNotIn(custom_password, output.getvalue())
        self.assertTrue(
            User.objects.get(phone="+201000000001").check_password(custom_password)
        )

    def test_reuses_same_named_global_categories(self):
        existing_root = Category.objects.create(title_en="Skin Care", is_published=True)
        existing_category = Category.objects.create(
            title_en="Cleansers & Micellar Water",
            parent=existing_root,
            is_published=True,
        )

        self.run_seed_command()

        self.assertEqual(
            Category.objects.filter(title_en="Cleansers & Micellar Water").count(), 1
        )
        self.assertTrue(existing_category.products.exists())

    def test_replace_demo_removes_previous_generated_catalog(self):
        store = Store.objects.create(title_en="Online Store", is_published=True)
        legacy_root = Category.objects.create(title_en="Fragrance", is_published=True)
        legacy_leaf = Category.objects.create(parent=legacy_root, title_en="Perfumes")
        # Shares a title with a current subcategory, but under another parent.
        legacy_bath = Category.objects.create(title_en="Bath & Body", is_published=True)
        legacy_twin = Category.objects.create(parent=legacy_bath, title_en="Deodorants")
        own_category = Category.objects.create(title_en="Gift Sets")
        legacy_brand = Brand.objects.create(title_en="Lattafa")
        kept_brand = Brand.objects.create(title_en="Unrelated Brand")
        Product.objects.create(
            store=store,
            category=legacy_leaf,
            brand=legacy_brand,
            title_en="Legacy perfume",
            description_en="Legacy demo product",
            sku="WASLA-DEMO-LEGACY",
        )
        Ad.objects.create(title_en="Demo: Fragrance Collection")

        with patch.dict(os.environ, {"ENV": "local"}):
            call_command(
                "seed_catalog", "--no-images", "--replace-demo", stdout=StringIO()
            )

        self.assertFalse(Product.objects.filter(sku="WASLA-DEMO-LEGACY").exists())
        self.assertFalse(Ad.objects.filter(title_en__startswith="Demo: ").exists())
        self.assertFalse(Brand.objects.filter(pk=legacy_brand.pk).exists())
        self.assertFalse(
            Category.objects.filter(
                pk__in=[legacy_root.pk, legacy_leaf.pk, legacy_bath.pk, legacy_twin.pk]
            ).exists()
        )
        self.assertTrue(Brand.objects.filter(pk=kept_brand.pk).exists())
        self.assertTrue(
            Category.objects.filter(pk=own_category.pk).exists(),
            "Categories the old seed never created are left alone.",
        )
        self.assertEqual(Product.objects.count(), 144)

    def test_image_download_only_accepts_catalog_image_host(self):
        with patch("urllib.request.urlopen") as urlopen:
            path = download_image("https://example.com/photo.jpg", "0000000000000")

        self.assertIsNone(path)
        urlopen.assert_not_called()

    def test_refuses_to_seed_staging_or_production(self):
        for environment in ("staging", "production"):
            with (
                self.subTest(environment=environment),
                patch.dict(os.environ, {"ENV": environment}),
                patch(
                    "apps.core.management.commands.seed_catalog.catalog_rows",
                    return_value=self.sample_rows,
                ),
            ):
                with self.assertRaisesMessage(
                    CommandError,
                    "seed_catalog is allowed only in local or development environments.",
                ):
                    call_command("seed_catalog", "--no-images", stdout=StringIO())

    @staticmethod
    def _domain_model_counts():
        return {
            model: model.objects.count()
            for model in (
                User,
                GuestUser,
                Ad,
                Brand,
                Store,
                Category,
                Product,
                ProductImage,
                ProductReview,
            )
        }


class DefaultMediaTests(SimpleTestCase):
    def test_default_media_is_initialized_when_missing(self):
        with (
            TemporaryDirectory() as media_root,
            override_settings(MEDIA_ROOT=media_root),
        ):
            ensure_default_media()

            installed_image = Path(media_root) / "default.jpeg"
            source_image = Path(__file__).resolve().parents[2] / "default.jpeg"
            self.assertTrue(installed_image.exists())
            self.assertEqual(installed_image.read_bytes(), source_image.read_bytes())

    def test_existing_default_media_is_not_overwritten(self):
        with (
            TemporaryDirectory() as media_root,
            override_settings(MEDIA_ROOT=media_root),
        ):
            installed_image = Path(media_root) / "default.jpeg"
            installed_image.write_bytes(b"custom image")

            ensure_default_media()

            self.assertEqual(installed_image.read_bytes(), b"custom image")


class HealthCheckTests(TestCase):
    def test_returns_service_unavailable_when_database_is_unreachable(self):
        with patch(
            "django.db.backends.utils.CursorWrapper.execute",
            side_effect=OperationalError("database unavailable"),
        ):
            response = self.client.get("/health/")

        self.assertEqual(response.status_code, 503)


class AdminDashboardTests(TestCase):
    def test_low_stock_metric_uses_available_quantity(self):
        brand = Brand.objects.create(title_en="Wasla", is_published=True)
        store = Store.objects.create(title_en="Main", is_published=True)
        category = Category.objects.create(title_en="Beauty", is_published=True)
        Product.objects.create(
            store=store,
            category=category,
            brand=brand,
            title_en="Reserved product",
            description_en="Reserved product",
            default_price="10.00",
            stock_quantity=10,
            reserved_quantity=7,
        )
        context = dashboard_callback(None, {})
        low_stock_stat = next(
            stat for stat in context["seller_stats"] if stat["icon"] == "warning"
        )

        self.assertEqual(low_stock_stat["value"], 1)
        self.assertEqual(context["low_stock_products"][0].available_stock, 3)

    def test_dashboard_hides_data_and_actions_without_model_permissions(self):
        staff = User.objects.create_user(
            phone="+201000000010",
            email="limited-dashboard@example.com",
            full_name="Limited Dashboard Staff",
            password="pass-12345",
            is_active=True,
            is_staff=True,
        )
        staff.user_permissions.add(
            Permission.objects.get(
                codename="view_product",
                content_type__app_label="catalog",
            )
        )
        request = RequestFactory().get("/admin/")
        request.user = staff

        context = dashboard_callback(request, {})

        self.assertTrue(context["can_view_products"])
        self.assertFalse(context["can_view_reviews"])
        self.assertFalse(context["can_add_product"])
        self.assertEqual(context["recent_reviews"], [])
        self.assertNotIn(
            "Customers", {str(stat["title"]) for stat in context["seller_stats"]}
        )


class AdminDashboardPublishingTests(TestCase):
    def setUp(self):
        self.brand = Brand.objects.create(title_en="Wasla", is_published=True)
        self.store = Store.objects.create(title_en="Main", is_published=True)
        self.category = Category.objects.create(title_en="Beauty", is_published=True)
        self.hidden_category = Category.objects.create(
            title_en="Hidden", is_published=False
        )

    def product(self, title, category=None, **fields):
        return Product.objects.create(
            store=self.store,
            category=category or self.category,
            brand=self.brand,
            title_en=title,
            description_en=title,
            default_price="10.00",
            stock_quantity=20,
            **fields,
        )

    @staticmethod
    def health(context, label):
        return next(
            item["value"]
            for item in context["catalog_health"]
            if str(item["label"]) == label
        )

    def test_counts_products_by_publication_state(self):
        now = timezone.now()
        live = self.product("Live", sku="LIVE-1", is_published=True)
        self.product("Draft")
        self.product(
            "Scheduled",
            sku="SCHED-1",
            is_published=True,
            published_at=now + timedelta(days=1),
        )
        self.product(
            "Hidden",
            category=self.hidden_category,
            sku="HIDDEN-1",
            is_published=True,
        )
        Ad.objects.create(title_en="Live ad", is_published=True)
        Ad.objects.create(title_en="Draft ad")

        context = dashboard_callback(None, {})

        live_stat = next(
            stat for stat in context["seller_stats"] if stat["icon"] == "storefront"
        )
        self.assertEqual(live_stat["value"], 1)
        self.assertEqual(self.health(context, "Draft products"), 1)
        self.assertEqual(self.health(context, "Scheduled products"), 1)
        self.assertEqual(self.health(context, "Hidden by catalog"), 1)
        self.assertEqual(self.health(context, "Missing SKU"), 1)
        self.assertEqual(self.health(context, "Live ads"), 1)

        queue = {p.title_en: p.publication_status for p in context["publishing_queue"]}
        self.assertEqual(
            queue, {"Draft": "draft", "Scheduled": "scheduled", "Hidden": "hidden"}
        )
        self.assertNotIn(live.pk, [p.pk for p in context["publishing_queue"]])

    def test_dashboard_page_renders_publishing_queue(self):
        self.product("Draft")
        admin = User.objects.create_superuser(
            phone="+201000000000",
            email="admin@example.com",
            full_name="Admin",
            password="pass-12345",
        )
        self.client.force_login(admin)

        response = self.client.get("/admin/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Not Live Yet")
        self.assertContains(response, "Draft")


class DeploymentConfigurationTests(SimpleTestCase):
    def test_default_host_ports_do_not_overlap_between_environments(self):
        project_root = Path(__file__).resolve().parents[2]
        workflow = (project_root / ".github/workflows/deploy.yaml").read_text()

        expected_defaults = (
            'django_port="${DEV_DJANGO_PORT:-8000}"',
            'django_port="${STAGE_DJANGO_PORT:-8001}"',
            'django_port="${MASTER_DJANGO_PORT:-8002}"',
            'postgres_host_port="${DEV_POSTGRES_HOST_PORT:-5432}"',
            'postgres_host_port="${STAGE_POSTGRES_HOST_PORT:-5433}"',
            'postgres_host_port="${MASTER_POSTGRES_HOST_PORT:-5434}"',
        )

        for expected_default in expected_defaults:
            with self.subTest(expected_default=expected_default):
                self.assertIn(expected_default, workflow)

    def test_local_environment_template_does_not_override_deployed_security_defaults(
        self,
    ):
        project_root = Path(__file__).resolve().parents[2]
        environment_template = (project_root / ".env.example").read_text()

        for setting_name in (
            "SECURE_SSL_REDIRECT",
            "SECURE_HSTS_SECONDS",
            "SECURE_HSTS_INCLUDE_SUBDOMAINS",
            "SECURE_HSTS_PRELOAD",
        ):
            with self.subTest(setting_name=setting_name):
                self.assertNotIn(f"{setting_name}=", environment_template)


class SettingsSelectionTests(SimpleTestCase):
    @staticmethod
    def import_settings(script="import project.settings", **overrides):
        project_root = Path(__file__).resolve().parents[2]
        environment = {
            **os.environ,
            "DATABASE_TYPE": "sqlite3",
            "SQLITE_NAME": ":memory:",
            **overrides,
        }
        return subprocess.run(
            [sys.executable, "-c", script],
            cwd=project_root,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_unknown_environment_fails_closed(self):
        result = self.import_settings(ENV="prodution")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ENV must be one of", result.stderr)

    def test_deployed_environments_enable_preload_eligible_hsts(self):
        for environment in ("staging", "production"):
            with self.subTest(environment=environment):
                result = self.import_settings(
                    script=(
                        "from django.conf import settings; "
                        "assert settings.SECURE_HSTS_SECONDS >= 31536000; "
                        "assert settings.SECURE_HSTS_INCLUDE_SUBDOMAINS is True; "
                        "assert settings.SECURE_HSTS_PRELOAD is True"
                    ),
                    ENV=environment,
                    SECRET_KEY=(
                        "production-secret-key-with-more-than-fifty-characters-12345"
                    ),
                    ALLOWED_HOSTS="api.example.com",
                    TRUSTED_PROXY_COUNT="1",
                    AUTH_OTP_DELIVERY_BACKEND=(
                        "apps.accounts.otp.WebhookOtpDeliveryBackend"
                    ),
                    AUTH_OTP_WEBHOOK_URL="https://sms.example.com/otp",
                    AUTH_OTP_WEBHOOK_TOKEN="test-token",
                )

                self.assertEqual(result.returncode, 0, result.stderr)

    def test_development_environment_uses_static_otp_by_default(self):
        result = self.import_settings(
            script=(
                "from django.conf import settings; "
                "assert settings.AUTH_OTP_STATIC_CODE == '777777'; "
                "assert settings.DEBUG is False"
            ),
            ENV="development",
            DEBUG="false",
            SECRET_KEY=("development-secret-key-with-more-than-fifty-characters-12345"),
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_development_environment_rejects_weak_secret_key(self):
        result = self.import_settings(ENV="development", SECRET_KEY="weak")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SECRET_KEY must be a strong value", result.stderr)

    def test_deployed_public_host_configuration_allows_internal_health_probe(self):
        result = self.import_settings(
            script=(
                "import django; django.setup(); "
                "from django.test import Client; "
                "from django.conf import settings; "
                "assert settings.ALLOWED_HOSTS == ['api.example.com', '127.0.0.1']; "
                "assert Client().get('/health/', HTTP_HOST='127.0.0.1', "
                "HTTP_X_FORWARDED_PROTO='https').status_code == 200"
            ),
            DJANGO_SETTINGS_MODULE="project.settings",
            ENV="production",
            SECRET_KEY="production-secret-key-with-more-than-fifty-characters-12345",
            ALLOWED_HOSTS="api.example.com",
            TRUSTED_PROXY_COUNT="1",
            AUTH_OTP_DELIVERY_BACKEND="apps.accounts.otp.WebhookOtpDeliveryBackend",
            AUTH_OTP_WEBHOOK_URL="https://sms.example.com/otp",
            AUTH_OTP_WEBHOOK_TOKEN="test-token",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_deployed_environments_disable_static_otp(self):
        for environment in ("staging", "production"):
            with self.subTest(environment=environment):
                result = self.import_settings(
                    script=(
                        "from django.conf import settings; "
                        "assert settings.AUTH_OTP_STATIC_CODE == ''"
                    ),
                    ENV=environment,
                    SECRET_KEY=(
                        "production-secret-key-with-more-than-fifty-characters-12345"
                    ),
                    ALLOWED_HOSTS="api.example.com",
                    TRUSTED_PROXY_COUNT="1",
                    AUTH_OTP_DELIVERY_BACKEND=(
                        "apps.accounts.otp.WebhookOtpDeliveryBackend"
                    ),
                    AUTH_OTP_WEBHOOK_URL="https://sms.example.com/otp",
                    AUTH_OTP_WEBHOOK_TOKEN="test-token",
                )

                self.assertEqual(result.returncode, 0, result.stderr)

    def test_deployed_email_otp_requires_real_smtp_backend(self):
        result = self.import_settings(
            ENV="production",
            SECRET_KEY="production-secret-key-with-more-than-fifty-characters-12345",
            ALLOWED_HOSTS="api.example.com",
            TRUSTED_PROXY_COUNT="1",
            AUTH_OTP_DELIVERY_BACKEND=("apps.accounts.otp.EmailOtpDeliveryBackend"),
            EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend",
            EMAIL_HOST="smtp.example.com",
            EMAIL_HOST_USER="smtp-user",
            EMAIL_HOST_PASSWORD="smtp-password",
            EMAIL_USE_TLS="True",
            EMAIL_USE_SSL="False",
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SMTP email backend", result.stderr)

    def test_deployed_email_otp_accepts_complete_smtp_configuration(self):
        result = self.import_settings(
            ENV="production",
            SECRET_KEY="production-secret-key-with-more-than-fifty-characters-12345",
            ALLOWED_HOSTS="api.example.com",
            TRUSTED_PROXY_COUNT="1",
            AUTH_OTP_DELIVERY_BACKEND=("apps.accounts.otp.EmailOtpDeliveryBackend"),
            EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
            EMAIL_HOST="smtp.example.com",
            EMAIL_HOST_USER="smtp-user",
            EMAIL_HOST_PASSWORD="smtp-password",
            EMAIL_USE_TLS="True",
            EMAIL_USE_SSL="False",
            DEFAULT_FROM_EMAIL="otp@example.com",
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_deployed_email_otp_requires_configured_sender_address(self):
        result = self.import_settings(
            ENV="production",
            SECRET_KEY="production-secret-key-with-more-than-fifty-characters-12345",
            ALLOWED_HOSTS="api.example.com",
            TRUSTED_PROXY_COUNT="1",
            AUTH_OTP_DELIVERY_BACKEND=("apps.accounts.otp.EmailOtpDeliveryBackend"),
            EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
            EMAIL_HOST="smtp.example.com",
            EMAIL_HOST_USER="smtp-user",
            EMAIL_HOST_PASSWORD="smtp-password",
            EMAIL_USE_TLS="True",
            EMAIL_USE_SSL="False",
            DEFAULT_FROM_EMAIL="no-reply@wasla.local",
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DEFAULT_FROM_EMAIL", result.stderr)

    def test_deployed_settings_reject_unsupported_otp_backend(self):
        result = self.import_settings(
            ENV="production",
            SECRET_KEY="production-secret-key-with-more-than-fifty-characters-12345",
            ALLOWED_HOSTS="api.example.com",
            TRUSTED_PROXY_COUNT="1",
            AUTH_OTP_DELIVERY_BACKEND="custom.otp.Backend",
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("supported OTP delivery backend", result.stderr)


class ArabicCatalogTests(SimpleTestCase):
    def test_every_project_message_has_an_arabic_translation(self):
        project_root = Path(__file__).resolve().parents[2]
        source_messages = set()

        for source_root in (project_root / "apps", project_root / "project"):
            for path in source_root.rglob("*.py"):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "_"
                        and node.args
                        and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)
                    ):
                        source_messages.add(node.args[0].value)

        translation_tag = re.compile(
            r"""{%\s*trans\s+(?P<message>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')"""
        )
        for path in (project_root / "templates").rglob("*.html"):
            template = path.read_text(encoding="utf-8")
            source_messages.update(
                ast.literal_eval(match.group("message"))
                for match in translation_tag.finditer(template)
            )

        catalog = self._read_catalog(
            project_root / "locale" / "ar" / "LC_MESSAGES" / "django.po"
        )
        missing = sorted(
            message for message in source_messages if not catalog.get(message)
        )

        self.assertEqual(missing, [], f"Missing Arabic translations: {missing}")

    @staticmethod
    def _read_catalog(path):
        lines = path.read_text(encoding="utf-8").splitlines()
        catalog = {}
        index = 0

        while index < len(lines):
            if not lines[index].startswith("msgid "):
                index += 1
                continue

            msgid_parts = [lines[index][6:]]
            index += 1
            while index < len(lines) and lines[index].startswith('"'):
                msgid_parts.append(lines[index])
                index += 1

            if index >= len(lines) or not lines[index].startswith("msgstr "):
                continue

            msgstr_parts = [lines[index][7:]]
            index += 1
            while index < len(lines) and lines[index].startswith('"'):
                msgstr_parts.append(lines[index])
                index += 1

            msgid = "".join(ast.literal_eval(part) for part in msgid_parts)
            msgstr = "".join(ast.literal_eval(part) for part in msgstr_parts)
            if msgid:
                catalog[msgid] = msgstr

        return catalog


class PublicFormsAndCorsTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.client = APIClient()

    def test_newsletter_subscription_is_case_insensitive_and_idempotent(self):
        first = self.client.post(
            reverse("newsletter"),
            {"email": "News@Example.com"},
            format="json",
        )
        second = self.client.post(
            reverse("newsletter"),
            {"email": "news@example.com"},
            format="json",
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(first.data["data"]["email"], "news@example.com")
        self.assertNotIn("created", first.data["data"])
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second.data["data"]["email"], "news@example.com")
        self.assertEqual(NewsletterSubscriber.objects.count(), 1)

    def test_newsletter_reactivates_inactive_subscriber(self):
        NewsletterSubscriber.objects.create(email="quiet@example.com", is_active=False)

        response = self.client.post(
            reverse("newsletter"),
            {"email": "quiet@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["data"]["is_active"])
        self.assertTrue(
            NewsletterSubscriber.objects.get(email="quiet@example.com").is_active
        )

    def test_contact_message_is_stored_and_validated(self):
        response = self.client.post(
            reverse("contact"),
            {
                "name": "Customer",
                "email": "Customer@Example.com",
                "phone": "+201000000000",
                "subject": "Question",
                "message": "Need help",
            },
            format="json",
        )
        invalid = self.client.post(
            reverse("contact"),
            {"email": "customer@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["data"]["email"], "customer@example.com")
        self.assertEqual(ContactMessage.objects.count(), 1)
        self.assertEqual(invalid.status_code, status.HTTP_400_BAD_REQUEST)

    @override_settings(CORS_ALLOWED_ORIGINS=["https://shop.example.com"])
    def test_cors_preflight_and_headers_respect_allowed_origins(self):
        preflight = self.client.options(
            reverse("products-list"),
            HTTP_ORIGIN="https://shop.example.com",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
        )
        allowed_get = self.client.get(
            reverse("products-list"), HTTP_ORIGIN="https://shop.example.com"
        )
        denied_get = self.client.get(
            reverse("products-list"), HTTP_ORIGIN="https://evil.example.com"
        )

        self.assertEqual(preflight.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            preflight["Access-Control-Allow-Origin"], "https://shop.example.com"
        )
        self.assertIn("X-Guest-Token", preflight["Access-Control-Allow-Headers"])
        self.assertEqual(
            allowed_get["Access-Control-Allow-Origin"],
            "https://shop.example.com",
        )
        self.assertNotIn("Access-Control-Allow-Origin", denied_get)

    def test_cors_varies_on_origin_even_if_origin_is_missing_or_denied(self):
        with override_settings(CORS_ALLOWED_ORIGINS=["https://shop.example.test"]):
            for headers in ({}, {"HTTP_ORIGIN": "https://untrusted.example.test"}):
                response = self.client.get(reverse("health_check"), **headers)
                self.assertIn("Origin", response["Vary"])
                self.assertNotIn("Access-Control-Allow-Origin", response)

    def test_contact_write_rolls_back_if_audit_log_fails(self):
        with patch(
            "apps.core.signals.write_audit_log",
            side_effect=RuntimeError("Audit failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse("contact"),
                    {
                        "name": "Customer",
                        "email": "customer@example.test",
                        "message": "Help",
                    },
                    content_type="application/json",
                )
        self.assertFalse(
            ContactMessage.objects.filter(email="customer@example.test").exists()
        )
