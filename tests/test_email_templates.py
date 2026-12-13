"""Unit tests for transactional email copy."""

from app.domain.enums import UiLanguage
from app.email.templates import password_reset_email, verification_email


def test_english_verification_email_contains_link() -> None:
    content = verification_email(
        language=UiLanguage.EN,
        display_name="Giorgi",
        verify_url="http://127.0.0.1:8000/verify-email.html?token=abc",
    )
    assert "Confirm your email address" in content.subject
    assert "expires in 24 hours" in content.text_body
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


def test_html_escapes_display_name_and_url() -> None:
    evil_name = '<a href="https://evil.example">Verify here</a>'
    evil_url = 'http://example.test/verify-email.html?token=abc" onclick="alert(1)'
    content = verification_email(
        language=UiLanguage.EN,
        display_name=evil_name,
        verify_url=evil_url,
    )
    assert '<a href="https://evil.example">' not in content.html_body
    assert "&lt;a href=" in content.html_body
    assert 'onclick="alert(1)' not in content.html_body
    assert "&quot; onclick=&quot;" in content.html_body
    assert evil_name in content.text_body

    reset = password_reset_email(
        language=UiLanguage.EN,
        display_name="<script>alert(1)</script>",
        reset_url="http://example.test/reset-password.html?token=xyz",
    )
    assert "<script>" not in reset.html_body
    assert "&lt;script&gt;" in reset.html_body


def test_expiry_and_georgian_reset_copy() -> None:
    content = password_reset_email(
        language=UiLanguage.KA,
        display_name="ნინო",
        reset_url="http://example.test/reset-password.html?token=r1",
        expires_hours=2,
    )
    assert "პაროლის აღდგენა" in content.subject
    assert "2 საათის" in content.text_body
    assert 'lang="ka"' in content.html_body
    assert 'href="http://example.test/reset-password.html?token=r1"' in content.html_body
    one = verification_email(
        language=UiLanguage.EN, display_name="A", verify_url="http://x.test/v", expires_hours=1
    )
    assert "expires in 1 hour." in one.text_body
