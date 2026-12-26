from hashlib import sha256

from rest_framework.request import Request
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.accounts.managers import login_identifier


class AuthIPRateThrottle(SimpleRateThrottle):
    scope = "auth_ip"

    def get_cache_key(self, request: Request, view: APIView) -> str:
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class GuestUserRateThrottle(AuthIPRateThrottle):
    scope = "guest_user"


class AuthPhoneRateThrottle(SimpleRateThrottle):
    scope = "auth_phone"

    def get_cache_key(self, request: Request, view: APIView) -> str | None:
        get_value = getattr(request.data, "get", None)
        if get_value is None:
            return None
        _, identifier = login_identifier(
            str(get_value("phone") or ""), str(get_value("email") or "")
        )
        if not identifier:
            return None

        phone_digest = sha256(identifier.encode()).hexdigest()
        return self.cache_format % {
            "scope": self.scope,
            "ident": phone_digest,
        }
