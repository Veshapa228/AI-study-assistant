"""Tests for upload validation and content sniffing (FR-DOC-1, FR-DOC-2)."""

import io
import zipfile

import pytest

from app.documents.types import DocumentFormat, detect_document_format
from app.documents.validation import (
    compute_content_hash,
    validate_upload_bytes,
    validate_upload_size,
)
from app.domain.exceptions import FileTooLargeError, UnsupportedFileTypeError
from tests.document_samples import build_docx, build_pdf, build_pptx

LIMITS = {"max_bytes": 10 * 1024 * 1024, "max_uncompressed_bytes": 100 * 1024 * 1024}


def _zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_validate_upload_size_raises_when_over_limit() -> None:
    with pytest.raises(FileTooLargeError) as exc_info:
        validate_upload_size(101, max_bytes=100)

    assert exc_info.value.code == "PAYLOAD_TOO_LARGE"
    assert exc_info.value.details["max_bytes"] == 100


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (build_pdf("Page one"), DocumentFormat.PDF),
        (build_docx("Paragraph"), DocumentFormat.DOCX),
        (build_pptx("Slide"), DocumentFormat.PPTX),
    ],
)
def test_real_documents_are_detected(data: bytes, expected: DocumentFormat) -> None:
    assert validate_upload_bytes(data, **LIMITS) == expected


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"MZ" + b"\x00" * 64, id="renamed-executable"),
        pytest.param(b"", id="empty-file"),
        pytest.param(_zip({"notes.txt": b"hello"}), id="plain-zip"),
        pytest.param(
            _zip({"[Content_Types].xml": b"<Types/>", "docs/word/document.xml": b"<x/>"}),
            id="office-part-in-wrong-folder",
        ),
        pytest.param(b"PK\x03\x04 not really a zip", id="corrupt-zip"),
    ],
)
def test_non_documents_are_rejected(data: bytes) -> None:
    assert detect_document_format(data) is None
    with pytest.raises(UnsupportedFileTypeError) as exc_info:
        validate_upload_bytes(data, **LIMITS)

    assert exc_info.value.code == "UNSUPPORTED_MEDIA_TYPE"


def test_office_file_that_unpacks_too_large_is_rejected() -> None:
    data = build_docx("Small paragraph")

    with pytest.raises(FileTooLargeError):
        validate_upload_bytes(data, max_bytes=len(data), max_uncompressed_bytes=1_000)


def test_compute_content_hash_is_stable() -> None:
    data = b"same bytes"
    assert compute_content_hash(data) == compute_content_hash(data)
    assert compute_content_hash(data) != compute_content_hash(b"other")
    assert len(compute_content_hash(data)) == 64
