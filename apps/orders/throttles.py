from hashlib import sha256

from rest_framework.request import Request
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView


class CartOwnerRateThrottle(SimpleRateThrottle):
    scope = "cart"

    def get_cache_key(self, request: Request, view: APIView) -> str:
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            ident = f"user:{user.pk}"
        else:
            guest_token = request.headers.get("X-Guest-Token", "").strip()
            if guest_token:
                digest = sha256(guest_token.encode()).hexdigest()
                ident = f"guest:{digest}"
            else:
                ident = f"ip:{self.get_ident(request)}"
        return self.cache_format % {"scope": self.scope, "ident": ident}


class CartRateThrottle(CartOwnerRateThrottle):
    scope = "cart"


class CheckoutRateThrottle(CartOwnerRateThrottle):
    scope = "checkout"
