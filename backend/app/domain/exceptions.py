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


class PermissionDeniedError(DomainError):
    """The authenticated user is not allowed to perform the action."""

    code = "FORBIDDEN"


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
