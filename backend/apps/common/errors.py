"""Domain exceptions, and the HTTP status each maps to.

Errors carry an Arabic message alongside the English one. The console is fully
bilingual (FR-I18N-01…06) and an error is exactly the moment a user most needs
to read something in their own language, so it would be poor to localise every
label and then return a server error only in English.
"""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """Base class for an error that is the caller's to fix."""

    code = "error"
    status = 400
    message_ar = ""

    def __init__(
        self,
        message: str,
        *,
        message_ar: str = "",
        field: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.message_ar = message_ar or self.message_ar
        self.field = field
        self.detail = detail

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "messageAr": self.message_ar,
            "field": self.field,
            "detail": self.detail,
        }


class NotFound(DomainError):
    code = "not_found"
    status = 404
    message_ar = "غير موجود"


class PermissionDenied(DomainError):
    """FR-RBAC-02 — authorisation is decided server-side, and refused here."""

    code = "permission_denied"
    status = 403
    message_ar = "غير مصرح بهذا الإجراء"


class AuthenticationRequired(DomainError):
    code = "authentication_required"
    status = 401
    message_ar = "تسجيل الدخول مطلوب"


class MfaRequired(DomainError):
    """Credentials were correct but a second factor is outstanding."""

    code = "mfa_required"
    status = 401
    message_ar = "مطلوب التحقق بخطوتين"


class ValidationFailed(DomainError):
    code = "validation_failed"
    status = 422
    message_ar = "البيانات المدخلة غير صحيحة"


class Conflict(DomainError):
    code = "conflict"
    status = 409
    message_ar = "تعارض في الحالة"


class QuotaExceeded(DomainError):
    """FR-QUO — refused with a clear message naming the limit (AC-M1-09)."""

    code = "quota_exceeded"
    status = 409
    message_ar = "تم تجاوز الحد المسموح"


class IllegalTransition(Conflict):
    """A case or takedown state change the state machine does not allow."""

    code = "illegal_transition"
    message_ar = "انتقال غير مسموح في مسار الحالة"


class SeparationOfDutiesViolation(PermissionDenied):
    """FR-RBAC-01 — the drafter of a takedown may not approve it."""

    code = "separation_of_duties"
    message_ar = "لا يمكن للمُعد اعتماد طلبه"


class RateLimited(DomainError):
    code = "rate_limited"
    status = 429
    message_ar = "تم تجاوز معدل الطلبات المسموح"

    def __init__(self, message: str, *, retry_after: int = 60, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        self.retry_after = retry_after


class AdapterUnavailable(DomainError):
    """An external subsystem is not reachable.

    Distinct from a bug on our side: FR-AI-10 requires detection, scoring and
    case creation to continue when the model gateway is down, so callers
    catch this specifically and degrade rather than fail.
    """

    code = "adapter_unavailable"
    status = 503
    message_ar = "الخدمة الخارجية غير متاحة حالياً"

    def __init__(self, adapter: str, message: str = "", **kwargs: Any) -> None:
        super().__init__(message or f"{adapter} is unavailable", **kwargs)
        self.adapter = adapter
