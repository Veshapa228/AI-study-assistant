"""Email address normalisation for storage and lookup."""


def normalize_email(email: str) -> str:
    """Strip surrounding whitespace and lower-case the address.

    Comparison and uniqueness use this form so ``User@Example.com`` and ``user@example.com``
    are treated as the same account (FR-AUTH-1).
    """
    return email.strip().lower()
