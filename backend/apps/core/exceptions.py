"""Global DRF exception handler with consistent JSON error formatting."""
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler


def _extract_message(detail: Any) -> str:
    if isinstance(detail, dict):
        if "detail" in detail:
            return str(detail["detail"])
        first_key = next(iter(detail))
        val = detail[first_key]
        if isinstance(val, list) and val:
            return f"{first_key}: {val[0]}"
        return f"{first_key}: {val}"
    if isinstance(detail, list) and detail:
        return str(detail[0])
    return str(detail)


def custom_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Format all DRF & common Django errors into a uniform JSON envelope."""
    if isinstance(exc, DjangoValidationError):
        exc = ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages)

    response = exception_handler(exc, context)

    if response is None:
        if isinstance(exc, IntegrityError):
            return Response(
                {
                    "success": False,
                    "error": {
                        "code": "conflict",
                        "message": "A database constraint conflict occurred.",
                        "details": {"detail": str(exc)},
                    },
                },
                status=status.HTTP_409_CONFLICT,
            )
        return None

    code = "error"
    if isinstance(exc, APIException):
        code = getattr(exc, "default_code", "error")
        if hasattr(exc, "get_codes"):
            codes = exc.get_codes()
            if isinstance(codes, str):
                code = codes

    message = _extract_message(response.data)
    response.data = {
        "success": False,
        "error": {
            "code": str(code),
            "message": message,
            "details": response.data,
        },
    }
    return response
