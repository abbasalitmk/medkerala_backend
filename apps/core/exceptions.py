from typing import Any

from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    NotAuthenticated,
    NotFound,
    PermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError


class DomainError(Exception):
    """Application-level domain error mapped to the standard API error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        super().__init__(message)


def _format_error(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
        }
    }


def _normalize_details(data: Any) -> dict[str, Any]:
    if isinstance(data, dict):
        return data
    if isinstance(data, list):
        return {"non_field_errors": data}
    return {"detail": str(data)}


def custom_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Wrap DRF and DomainError exceptions into the API spec §1.1 error envelope."""
    if isinstance(exc, DomainError):
        return Response(
            _format_error(exc.code, exc.message, exc.details),
            status=exc.status_code,
        )

    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, ValidationError):
        response.data = _format_error(
            "VALIDATION_ERROR",
            "Some fields are invalid.",
            _normalize_details(response.data),
        )
        return response

    if isinstance(exc, (InvalidToken, TokenError, AuthenticationFailed)):
        response.data = _format_error(
            "TOKEN_INVALID",
            "Authentication credentials were invalid or expired.",
        )
        return response

    if isinstance(exc, NotAuthenticated):
        response.data = _format_error(
            "NOT_AUTHENTICATED",
            "Authentication credentials were not provided.",
        )
        return response

    if isinstance(exc, PermissionDenied):
        response.data = _format_error(
            "PERMISSION_DENIED",
            str(exc.detail),
        )
        return response

    if isinstance(exc, (Http404, NotFound)):
        response.data = _format_error(
            "NOT_FOUND",
            "The requested resource was not found.",
        )
        return response

    if isinstance(exc, Throttled):
        details = {"wait_seconds": int(exc.wait)} if exc.wait is not None else {}
        response.data = _format_error(
            "THROTTLED",
            "Request was throttled. Try again later.",
            details,
        )
        return response

    if isinstance(exc, APIException):
        code = str(getattr(exc, "default_code", "ERROR")).upper()
        response.data = _format_error(code, str(exc.detail))
        return response

    return response
