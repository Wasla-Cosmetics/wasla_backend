from collections.abc import Mapping
from typing import Any

from rest_framework.views import exception_handler

from apps.core.responses import build_response, extract_error_payload


def flatten_errors(errors: Any) -> Any:
    if isinstance(errors, list):
        if not errors:
            return errors
        flattened = [flatten_errors(item) for item in errors]
        flattened = [item for item in flattened if item not in ("", {}, [])]
        if not flattened:
            return []
        if len(flattened) == 1:
            return flattened[0]
        if all(isinstance(item, str) for item in flattened):
            return " ".join(flattened)
        return flattened

    if not isinstance(errors, Mapping):
        return errors

    flattened_errors = {}

    for key, value in errors.items():
        if isinstance(value, (Mapping, list)):
            flattened_errors[key] = flatten_errors(value)
        else:
            flattened_errors[key] = value

    return flattened_errors


def custom_exception_handler(exc: Exception, context: dict[str, Any]) -> Any:
    response = exception_handler(exc, context)

    if response:
        errors = flatten_errors(response.data)
        message, errors = extract_error_payload(errors, response.status_code)
        response.data = build_response(
            status_code=response.status_code,
            message=message,
            data={},
            errors=errors,
        )

    return response
