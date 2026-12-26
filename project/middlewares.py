from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseBase
from django.utils.cache import patch_vary_headers
from rest_framework.response import Response

from apps.core.responses import normalize_response_payload


class CorsMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        origin = request.headers.get("Origin", "")
        allowed = bool(origin and origin in settings.CORS_ALLOWED_ORIGINS)
        is_preflight = request.method == "OPTIONS" and bool(
            request.headers.get("Access-Control-Request-Method")
        )
        if is_preflight and allowed:
            response: HttpResponseBase = HttpResponse(status=204)
            self._add_cors_headers(response, origin)
            return response

        response = self.get_response(request)
        if allowed:
            self._add_cors_headers(response, origin)
        patch_vary_headers(response, ["Origin"])
        return response

    @staticmethod
    def _add_cors_headers(response: HttpResponseBase, origin: str) -> None:
        response["Access-Control-Allow-Origin"] = origin
        response["Access-Control-Allow-Methods"] = (
            "GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS"
        )
        response["Access-Control-Allow-Headers"] = (
            "Authorization, Content-Type, Accept, Accept-Language, "
            "X-Guest-Token, Idempotency-Key"
        )
        response["Access-Control-Max-Age"] = "86400"
        patch_vary_headers(response, ["Origin"])


class UnifiedAPIResponseMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        return self.get_response(request)

    def process_template_response(
        self, request: HttpRequest, response: HttpResponseBase
    ) -> HttpResponseBase:
        self.wrap_response(response)
        return response

    def wrap_response(self, response: HttpResponseBase) -> None:
        if isinstance(response, Response) and not response.is_rendered:
            response.data = normalize_response_payload(
                response.data,
                response.status_code,
            )
