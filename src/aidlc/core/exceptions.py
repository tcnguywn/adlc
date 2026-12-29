"""Unified domain exceptions rendered consistently by FastAPI error handlers."""

from __future__ import annotations

from typing import Any


class AiDlcError(Exception):
    """Base structured platform error."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details

    def to_envelope(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }
        }


class DefinitionIntegrityError(AiDlcError):
    def __init__(self, violations: list[str]) -> None:
        super().__init__(
            code="DEFINITION_INTEGRITY_ERROR",
            message=f"Found {len(violations)} definition integrity violation(s).",
            status_code=500,
            details={"violations": violations},
        )


class BlobIntegrityError(AiDlcError):
    def __init__(self, message: str) -> None:
        super().__init__(code="BLOB_INTEGRITY_ERROR", message=message, status_code=500)


class StaleApprovalError(AiDlcError):
    def __init__(self, message: str) -> None:
        super().__init__(code="STALE_APPROVAL", message=message, status_code=409)


class NotFoundError(AiDlcError):
    def __init__(self, resource: str, identifier: str) -> None:
        super().__init__(
            code="NOT_FOUND",
            message=f"{resource} '{identifier}' not found.",
            status_code=404,
            details={"resource": resource, "id": identifier},
        )


class UnauthorizedError(AiDlcError):
    def __init__(self, message: str = "Authentication required.") -> None:
        super().__init__(code="UNAUTHORIZED", message=message, status_code=401)


class ForbiddenError(AiDlcError):
    def __init__(self, message: str = "Access forbidden.") -> None:
        super().__init__(code="FORBIDDEN", message=message, status_code=403)


class ConflictError(AiDlcError):
    def __init__(self, code: str, message: str, details: Any = None) -> None:
        super().__init__(code=code, message=message, status_code=409, details=details)
