"""Upload validation: size limits, content-type sniffing, and content hashing."""

from __future__ import annotations

import hashlib
import io
import zipfile

from app.documents.types import DocumentFormat, detect_document_format
from app.domain.exceptions import FileTooLargeError, UnsupportedFileTypeError


def validate_upload_size(size_bytes: int, *, max_bytes: int) -> None:
    """Enforce the per-file size limit (FR-DOC-1, HTTP 413)."""
    if size_bytes > max_bytes:
        raise FileTooLargeError(
            "This file exceeds the maximum upload size.",
            details={"size_bytes": size_bytes, "max_bytes": max_bytes},
        )


def validate_upload_bytes(
    data: bytes, *, max_bytes: int, max_uncompressed_bytes: int
) -> DocumentFormat:
    """Validate an upload and return its detected format.

    Raises:
        FileTooLargeError: The file, or the unpacked contents of an Office file, is too large.
        UnsupportedFileTypeError: The content is not a PDF, DOCX, or PPTX file (FR-DOC-2).
    """
    validate_upload_size(len(data), max_bytes=max_bytes)
    detected = detect_document_format(data)
    if detected is None:
        raise UnsupportedFileTypeError(
            "Only PDF, Word (DOCX), and PowerPoint (PPTX) files are supported.",
        )
    if detected is not DocumentFormat.PDF:
        _validate_archive_size(data, max_uncompressed_bytes=max_uncompressed_bytes)
    return detected


def _validate_archive_size(data: bytes, *, max_uncompressed_bytes: int) -> None:
    # Python's zipfile never decompresses more than an entry's declared size, so the sum of the
    # declared sizes bounds the memory the parsers can use (protection against "zip bombs").
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        total = sum(info.file_size for info in archive.infolist())
    if total > max_uncompressed_bytes:
        raise FileTooLargeError(
            "This file is too large to process.",
            details={"max_uncompressed_bytes": max_uncompressed_bytes},
        )


def compute_content_hash(data: bytes) -> str:
    """Return the SHA-256 hex digest of the raw file bytes (duplicate detection, FR-DOC-2)."""
    return hashlib.sha256(data).hexdigest()
