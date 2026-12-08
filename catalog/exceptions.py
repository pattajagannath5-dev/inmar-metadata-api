"""Centralized DRF exception handling and uniform JSON error formatting."""

import logging
from typing import Any

from django.db.models import ProtectedError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger("catalog.exceptions")

_STATUS_CODES_MAP: dict[int, str] = {
    status.HTTP_400_BAD_REQUEST: "bad_request",
    status.HTTP_401_UNAUTHORIZED: "unauthorized",
    status.HTTP_403_FORBIDDEN: "forbidden",
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_405_METHOD_NOT_ALLOWED: "method_not_allowed",
    status.HTTP_409_CONFLICT: "conflict",
    status.HTTP_500_INTERNAL_SERVER_ERROR: "internal_server_error",
}


def _extract_message_and_details(data: Any) -> tuple[str, Any]:
    """Normalize DRF error payloads into a summary message and optional details."""
    if isinstance(data, dict):
        if "detail" in data and len(data) == 1:
            return str(data["detail"]), None
        if "non_field_errors" in data and isinstance(data["non_field_errors"], list):
            first = str(data["non_field_errors"][0]) if data["non_field_errors"] else "Validation failed."
            return first, data
        return "Validation failed.", data
    if isinstance(data, list):
        first = str(data[0]) if data else "Request failed."
        return first, data
    return str(data), None


def _build_error_payload(
    *,
    code: str,
    status_code: int,
    message: str,
    details: Any = None,
) -> dict[str, Any]:
    """Construct the standard uniform error envelope returned by all API errors."""
    return {
        "error": {
            "code": code,
            "status_code": status_code,
            "message": message,
            "details": details,
        }
    }


def custom_exception_handler(exc: Exception, context: dict[str, Any]) -> Response:
    """Convert DRF, ProtectedError, and unexpected errors into a uniform JSON envelope."""
    view = context.get("view")
    view_name = view.__class__.__name__ if view is not None else "UnknownView"

    if isinstance(exc, ProtectedError):
        count = len(exc.protected_objects)
        model_name = "record"
        if view is not None and hasattr(view, "get_queryset"):
            try:
                model_name = view.get_queryset().model.__name__
            except Exception:  # pragma: no cover - defensive fallback
                pass
        message = (
            f"Cannot delete {model_name} because {count} child record(s) still reference it."
        )
        logger.warning("Protected delete conflict in %s: %s", view_name, message)
        return Response(
            _build_error_payload(
                code="protected_delete_conflict",
                status_code=status.HTTP_409_CONFLICT,
                message=message,
                details={"protected_count": count},
            ),
            status=status.HTTP_409_CONFLICT,
        )

    response = exception_handler(exc, context)
    if response is not None:
        code = _STATUS_CODES_MAP.get(response.status_code, "api_error")
        message, details = _extract_message_and_details(response.data)
        if response.status_code >= 500:
            logger.error("API %s error in %s: %s", response.status_code, view_name, message)
        else:
            logger.info("API %s response in %s: %s", response.status_code, view_name, message)
        response.data = _build_error_payload(
            code=code,
            status_code=response.status_code,
            message=message,
            details=details,
        )
        return response

    logger.exception("Unhandled exception in %s", view_name, exc_info=exc)
    return Response(
        _build_error_payload(
            code="internal_server_error",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            message="An unexpected internal server error occurred.",
            details=None,
        ),
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
