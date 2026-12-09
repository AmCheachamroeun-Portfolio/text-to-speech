"""Application errors with stable machine-readable codes.

Every error carries a human readable ``message`` and an actionable ``hint`` so the UI can
show something useful instead of a stack trace. Nothing in the app fails silently.
"""

from __future__ import annotations


class AppError(Exception):
    status_code = 400
    code = "app_error"

    def __init__(self, message: str, *, hint: str | None = None, code: str | None = None,
                 status_code: int | None = None, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.details = details or {}

    def to_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message,
                          "hint": self.hint, "details": self.details}}


class NotFound(AppError):
    status_code = 404
    code = "not_found"


class Conflict(AppError):
    status_code = 409
    code = "conflict"


class ValidationFailed(AppError):
    status_code = 422
    code = "validation_failed"


class UnsafePath(AppError):
    status_code = 400
    code = "unsafe_path"


class ModelNotReady(AppError):
    status_code = 409
    code = "model_not_ready"


class RuntimeUnavailable(AppError):
    status_code = 503
    code = "runtime_unavailable"


class ToolMissing(AppError):
    status_code = 503
    code = "tool_missing"


class InvalidAudio(AppError):
    status_code = 422
    code = "invalid_audio"


class Cancelled(Exception):
    """Raised inside a worker when the user cancelled the job at a safe boundary."""
