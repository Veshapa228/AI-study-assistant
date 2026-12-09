"""Domain enumerations stored as constrained text in the database."""

from enum import StrEnum


class UserRole(StrEnum):
    """Account privilege level (FR-ADMIN-1, FR-ADMIN-2)."""

    USER = "user"
    ADMIN = "admin"


class UiLanguage(StrEnum):
    """Interface language stored on the account (FR-I18N-1)."""

    EN = "en"
    KA = "ka"


class SecurityTokenPurpose(StrEnum):
    """One-time email-token purposes (FR-AUTH-2, FR-AUTH-4)."""

    VERIFY_EMAIL = "verify_email"
    RESET_PASSWORD = "reset_password"  # noqa: S105  # purpose label, not a secret
