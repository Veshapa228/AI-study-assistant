"""Unit tests for transactional email copy."""

from app.domain.enums import UiLanguage
from app.email.templates import verification_email


def test_english_verification_email_contains_link() -> None:
    content = verification_email(
        language=UiLanguage.EN,
        display_name="Giorgi",
        verify_url="http://127.0.0.1:8000/verify-email.html?token=abc",
    )
    assert "Verify your email" in content.subject
    assert "Giorgi" in content.text_body
    assert "token=abc" in content.text_body
    assert "token=abc" in content.html_body


def test_georgian_verification_email() -> None:
    content = verification_email(
        language=UiLanguage.KA,
        display_name="გიორგი",
        verify_url="http://example.test/verify-email.html?token=xyz",
    )
    assert "ელფოსტა" in content.subject
    assert "გიორგი" in content.text_body
