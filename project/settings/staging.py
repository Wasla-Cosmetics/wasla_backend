from project.settings.deployed import *

AUTH_OTP_STATIC_CODE = ""
SECURE_HSTS_SECONDS = int(env.get("SECURE_HSTS_SECONDS", "31536000"))
