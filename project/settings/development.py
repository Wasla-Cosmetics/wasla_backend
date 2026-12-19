from django.core.exceptions import ImproperlyConfigured

from project.settings.local import *

AUTH_OTP_STATIC_CODE = env.get("AUTH_OTP_STATIC_CODE") or "777777"

DEBUG = env_bool("DEBUG", False)

SECRET_KEY = env.get("SECRET_KEY", "")
if len(SECRET_KEY) < 50 or SECRET_KEY.startswith("django-insecure-"):
    raise ImproperlyConfigured(
        "SECRET_KEY must be a strong value of at least 50 characters in "
        "development deployments."
    )
