import os
from datetime import timedelta
from decimal import Decimal
from os import environ as env
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.templatetags.static import static
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    value = env.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    value = env.get(name, default)
    return [item.strip() for item in value.split(",") if item.strip()]


# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = env.get("SECRET_KEY", "django-insecure-local-development-key-change-me")

# Allowed hosts
ALLOWED_HOSTS = list(
    dict.fromkeys(
        [*env_list("ALLOWED_HOSTS", "localhost,127.0.0.1,0.0.0.0"), "127.0.0.1"]
    )
)
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")
FREE_SHIPPING_THRESHOLD = Decimal(env.get("FREE_SHIPPING_THRESHOLD", "4000"))
DEFAULT_CURRENCY = env.get("DEFAULT_CURRENCY", "EGP").strip().upper()
if (
    len(DEFAULT_CURRENCY) != 3
    or not DEFAULT_CURRENCY.isascii()
    or not DEFAULT_CURRENCY.isalpha()
):
    raise ImproperlyConfigured("DEFAULT_CURRENCY must be a three-letter currency code.")
if not FREE_SHIPPING_THRESHOLD.is_finite() or FREE_SHIPPING_THRESHOLD < 0:
    raise ImproperlyConfigured(
        "FREE_SHIPPING_THRESHOLD must be a finite non-negative amount."
    )

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = env_bool("DEBUG", True)

# Security settings for deployments behind a trusted reverse proxy.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = env_bool("SESSION_COOKIE_SECURE", False)
CSRF_COOKIE_SECURE = env_bool("CSRF_COOKIE_SECURE", False)
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", False)
SECURE_CONTENT_TYPE_NOSNIFF = True

# Application definition
BUILT_IN_APPS = [
    "unfold",
    "unfold.contrib.filters",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

MODELTRANSLATION_APPS = [
    "modeltranslation",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "mptt",
]

LOCAL_APPS = [
    "apps.core.apps.CoreConfig",
    "apps.accounts.apps.AccountsConfig",
    "apps.catalog.apps.CatalogConfig",
    "apps.orders.apps.OrdersConfig",
]

INSTALLED_APPS = MODELTRANSLATION_APPS + BUILT_IN_APPS + THIRD_PARTY_APPS + LOCAL_APPS

UNFOLD = {
    "SITE_TITLE": _("Wasla Marketplace Dashboard"),
    "SITE_HEADER": _("Wasla Marketplace"),
    "SITE_SUBHEADER": _("Catalog Dashboard"),
    "SITE_SYMBOL": "storefront",
    "DASHBOARD_CALLBACK": "apps.core.admin_dashboard.dashboard_callback",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "SHOW_BACK_BUTTON": True,
    "SHOW_LANGUAGES": True,
    "BORDER_RADIUS": "10px",
    "STYLES": [lambda request: static("admin/css/wasla-admin-actions.css")],
    "COLORS": {
        "base": {
            "50": "oklch(98.5% .002 247.839)",
            "100": "oklch(96.7% .003 264.542)",
            "200": "oklch(92.8% .006 264.531)",
            "300": "oklch(87.2% .01 258.338)",
            "400": "oklch(70.7% .022 261.325)",
            "500": "oklch(55.1% .027 264.364)",
            "600": "oklch(44.6% .03 256.802)",
            "700": "oklch(37.3% .034 259.733)",
            "800": "oklch(27.8% .033 256.848)",
            "900": "oklch(21% .034 264.665)",
            "950": "oklch(13% .028 261.692)",
        },
        "primary": {
            "50": "oklch(98.4% .014 180.72)",
            "100": "oklch(95.3% .051 180.801)",
            "200": "oklch(91% .096 180.426)",
            "300": "oklch(85.5% .138 181.071)",
            "400": "oklch(77.7% .152 181.912)",
            "500": "oklch(70.4% .14 182.503)",
            "600": "oklch(60% .118 184.704)",
            "700": "oklch(51.1% .096 186.391)",
            "800": "oklch(43.7% .078 188.216)",
            "900": "oklch(38.6% .063 188.416)",
            "950": "oklch(27.7% .046 192.524)",
        },
        "font": {
            "subtle-light": "var(--color-base-500)",
            "subtle-dark": "var(--color-base-400)",
            "default-light": "var(--color-base-600)",
            "default-dark": "var(--color-base-300)",
            "important-light": "var(--color-base-900)",
            "important-dark": "var(--color-base-100)",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": [
            {
                "title": _("Overview"),
                "separator": True,
                "items": [
                    {
                        "title": _("Catalog Dashboard"),
                        "icon": "dashboard",
                        "link": reverse_lazy("admin:index"),
                    },
                ],
            },
            {
                "title": _("Catalog"),
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": _("Products"),
                        "icon": "inventory_2",
                        "link": reverse_lazy("admin:catalog_product_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "catalog.view_product"
                        ),
                    },
                    {
                        "title": _("Categories"),
                        "icon": "category",
                        "link": reverse_lazy("admin:catalog_category_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "catalog.view_category"
                        ),
                    },
                    {
                        "title": _("Brands"),
                        "icon": "verified",
                        "link": reverse_lazy("admin:catalog_brand_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "catalog.view_brand"
                        ),
                    },
                    {
                        "title": _("Stores"),
                        "icon": "storefront",
                        "link": reverse_lazy("admin:catalog_store_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "catalog.view_store"
                        ),
                    },
                    {
                        "title": _("Advertisements"),
                        "icon": "campaign",
                        "link": reverse_lazy("admin:catalog_ad_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "catalog.view_ad"
                        ),
                    },
                    {
                        "title": _("Product Reviews"),
                        "icon": "reviews",
                        "link": reverse_lazy("admin:catalog_productreview_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "catalog.view_productreview"
                        ),
                    },
                ],
            },
            {
                "title": _("Orders and Delivery"),
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": _("Orders"),
                        "icon": "receipt_long",
                        "link": reverse_lazy("admin:orders_order_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "orders.view_order"
                        ),
                    },
                    {
                        "title": _("Delivery Areas"),
                        "icon": "local_shipping",
                        "link": reverse_lazy("admin:orders_deliveryarea_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "orders.view_deliveryarea"
                        ),
                    },
                    {
                        "title": _("Promo Codes"),
                        "icon": "sell",
                        "link": reverse_lazy("admin:orders_promocode_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "orders.view_promocode"
                        ),
                    },
                ],
            },
            {
                "title": _("Customers"),
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": _("Registered Customers"),
                        "icon": "group",
                        "link": reverse_lazy("admin:accounts_user_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "accounts.view_user"
                        ),
                    },
                    {
                        "title": _("Guest Sessions"),
                        "icon": "person_search",
                        "link": reverse_lazy("admin:accounts_guestuser_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "accounts.view_guestuser"
                        ),
                    },
                    {
                        "title": _("Customer Addresses"),
                        "icon": "location_on",
                        "link": reverse_lazy("admin:accounts_address_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "accounts.view_address"
                        ),
                    },
                ],
            },
            {
                "title": _("Administration"),
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": _("Staff Groups"),
                        "icon": "admin_panel_settings",
                        "link": reverse_lazy("admin:auth_group_changelist"),
                        "permission": lambda request: request.user.is_superuser,
                    },
                    {
                        "title": _("Audit Logs"),
                        "icon": "history",
                        "link": reverse_lazy("admin:core_auditlog_changelist"),
                        "permission": lambda request: request.user.has_perm(
                            "core.view_auditlog"
                        ),
                    },
                ],
            },
        ],
    },
}

BUILT_IN_MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "project.middlewares.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

LOCAL_MIDDLEWARE = [
    "apps.core.audit.AuditRequestMiddleware",
    "project.middlewares.UnifiedAPIResponseMiddleware",
]

MIDDLEWARE = BUILT_IN_MIDDLEWARE + LOCAL_MIDDLEWARE

# URL Configuration
ROOT_URLCONF = "project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# ASGI
ASGI_APPLICATION = "project.asgi.application"

# Database
DATABASE_TYPE = env["DATABASE_TYPE"]

if DATABASE_TYPE == "sqlite3":
    sqlite_name = Path(env["SQLITE_NAME"])
    if str(sqlite_name) != ":memory:" and not sqlite_name.is_absolute():
        sqlite_name = BASE_DIR / sqlite_name

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(sqlite_name),
        },
    }
elif DATABASE_TYPE == "postgres":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env["POSTGRES_DB"],
            "USER": env["POSTGRES_USER"],
            "PASSWORD": env["POSTGRES_PASSWORD"],
            "HOST": env["POSTGRES_HOST"],
            "PORT": env["POSTGRES_PORT"],
        },
    }
else:
    raise ImproperlyConfigured("DATABASE_TYPE must be either 'postgres' or 'sqlite3'.")

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# Internationalization
LANGUAGE_CODE = "en-us"

LANGUAGES = [
    ("en", _("English")),
    ("ar", _("Arabic")),
]

LOCALE_PATHS = [
    BASE_DIR / "locale",
]

MODELTRANSLATION_DEFAULT_LANGUAGE = "en"
MODELTRANSLATION_LANGUAGES = ("en", "ar")
MODELTRANSLATION_FALLBACK_LANGUAGES = ("en",)

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "api_throttle_cache",
        "OPTIONS": {
            "MAX_ENTRIES": 10_000,
            "CULL_FREQUENCY": 3,
        },
    }
}

# Static files (CSS, JavaScript, Images)
STATIC_URL = "static/"
STATIC_ROOT = os.path.join(BASE_DIR, "staticfiles")

# Media files
MEDIA_URL = "/media/"
MEDIA_ROOT = os.path.join(BASE_DIR, "media")

EMAIL_BACKEND = env.get(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend",
)
EMAIL_HOST = env.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(env.get("EMAIL_PORT", "25"))
EMAIL_HOST_USER = env.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", False)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)
EMAIL_TIMEOUT = int(env.get("EMAIL_TIMEOUT_SECONDS", "10"))
DEFAULT_FROM_EMAIL = env.get("DEFAULT_FROM_EMAIL", "no-reply@wasla.local")

AUTH_USER_MODEL = "accounts.User"
AUTH_OTP_TTL_MINUTES = int(env.get("AUTH_OTP_TTL_MINUTES", "5"))
AUTH_OTP_RESEND_SECONDS = int(env.get("AUTH_OTP_RESEND_SECONDS", "60"))
AUTH_OTP_MAX_ATTEMPTS = int(env.get("AUTH_OTP_MAX_ATTEMPTS", "5"))
AUTH_OTP_STATIC_CODE = env.get("AUTH_OTP_STATIC_CODE", "")
AUTH_OTP_DELIVERY_BACKEND = env.get(
    "AUTH_OTP_DELIVERY_BACKEND",
    "apps.accounts.otp.UnconfiguredOtpDeliveryBackend",
)
AUTH_OTP_WEBHOOK_URL = env.get("AUTH_OTP_WEBHOOK_URL", "")
AUTH_OTP_WEBHOOK_TOKEN = env.get("AUTH_OTP_WEBHOOK_TOKEN", "")
AUTH_OTP_WEBHOOK_TIMEOUT_SECONDS = int(
    env.get("AUTH_OTP_WEBHOOK_TIMEOUT_SECONDS", "10")
)
PASSWORD_RESET_TIMEOUT = int(env.get("PASSWORD_RESET_TIMEOUT", "600"))
GUEST_USER_TTL_DAYS = int(env.get("GUEST_USER_TTL_DAYS", "30"))
TRUSTED_PROXY_COUNT = int(env.get("TRUSTED_PROXY_COUNT", "0"))

if (
    AUTH_OTP_TTL_MINUTES <= 0
    or AUTH_OTP_RESEND_SECONDS < 0
    or not 1 <= AUTH_OTP_MAX_ATTEMPTS <= 32767
    or AUTH_OTP_WEBHOOK_TIMEOUT_SECONDS <= 0
    or PASSWORD_RESET_TIMEOUT <= 0
    or GUEST_USER_TTL_DAYS <= 0
    or EMAIL_TIMEOUT <= 0
    or TRUSTED_PROXY_COUNT < 0
):
    raise ImproperlyConfigured(
        "Invalid authentication, proxy, or delivery timeout settings."
    )

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.authentication.HeaderTokenAuthentication",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPageNumberPagination",
    "EXCEPTION_HANDLER": "project.exception_handler.custom_exception_handler",
    "COERCE_DECIMAL_TO_STRING": False,
    "NUM_PROXIES": TRUSTED_PROXY_COUNT,
    "PAGE_SIZE": 10,
    "DEFAULT_THROTTLE_RATES": {
        "auth_ip": env.get("AUTH_IP_THROTTLE_RATE", "20/minute"),
        "auth_phone": env.get("AUTH_PHONE_THROTTLE_RATE", "5/minute"),
        "guest_user": env.get("GUEST_USER_THROTTLE_RATE", "10/hour"),
        "catalog_search": env.get("CATALOG_SEARCH_THROTTLE_RATE", "30/minute"),
        "public_form": env.get("PUBLIC_FORM_THROTTLE_RATE", "20/hour"),
        "cart": env.get("CART_THROTTLE_RATE", "120/minute"),
        "checkout": env.get("CHECKOUT_THROTTLE_RATE", "20/minute"),
        "order_tracking": env.get("ORDER_TRACKING_THROTTLE_RATE", "20/hour"),
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=10),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}
