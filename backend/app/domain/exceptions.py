"""Domain exceptions for expected business-rule failures.

The API layer translates these into HTTP responses; the domain layer stays independent of HTTP.
Messages must be safe to show to end users.
"""

from typing import Any, ClassVar


class DomainError(Exception):
    """Base class for expected, user-facing business-rule failures."""

    code: ClassVar[str] = "DOMAIN_ERROR"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(DomainError):
    """The resource does not exist, or it belongs to another user."""

    code = "NOT_FOUND"


class ConflictError(DomainError):
    """The request conflicts with existing state, e.g. a duplicate name."""

    code = "CONFLICT"


class DuplicateDocumentError(ConflictError):
    """The user already uploaded a file with identical content (FR-DOC-2)."""

    code = "DUPLICATE_DOCUMENT"


class DocumentLimitReachedError(ConflictError):
    """The user has reached the per-user document limit (FR-DOC-1)."""

    code = "DOCUMENT_LIMIT_REACHED"


class PermissionDeniedError(DomainError):
    """The authenticated user is not allowed to perform the action."""

    code = "FORBIDDEN"


class ValidationError(DomainError):
    """A business rule rejected the input (e.g. password too short)."""

    code = "VALIDATION_ERROR"


class AuthenticationError(DomainError):
    """Login failed or the session is missing/invalid."""

    code = "NOT_AUTHENTICATED"


class InvalidCurrentPasswordError(DomainError):
    """The authenticated user submitted the wrong current password."""

    code = "INVALID_CURRENT_PASSWORD"


class ServiceUnavailableError(DomainError):
    """A required external dependency failed (e.g. email delivery)."""

    code = "SERVICE_UNAVAILABLE"


class RateLimitError(DomainError):
    """Too many attempts; the client should wait before retrying."""

    code = "TOO_MANY_REQUESTS"


class UsageQuotaExceededError(DomainError):
    """The user has reached a monthly AI token quota (FR-USAGE-1)."""

    code = "USAGE_QUOTA_EXCEEDED"


class FileTooLargeError(DomainError):
    """Uploaded file exceeds the configured size limit (FR-DOC-1)."""

    code = "PAYLOAD_TOO_LARGE"


class UnsupportedFileTypeError(DomainError):
    """File content does not match an allowed format (FR-DOC-2)."""

    code = "UNSUPPORTED_MEDIA_TYPE"


class EmptyDocumentError(DomainError):
    """No extractable text was found in the document (FR-DOC-4)."""

    code = "EMPTY_DOCUMENT"


class UnreadableDocumentError(DomainError):
    """The document is damaged or password-protected (FR-DOC-3)."""

    code = "UNREADABLE_DOCUMENT"
