"""Rules for files and photos attached to direct messages.

The type is decided from the file's first bytes, never from the name or the browser's claim,
and only a short list of everyday study formats is accepted. Images are shown inline; every
other file is only offered as a download.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.domain.exceptions import ValidationError

ATTACHMENT_MAX_BYTES = 10 * 1024 * 1024
NAME_MAX_LENGTH = 150

# Raster formats only: SVG can carry scripts, so it is never accepted.
IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})

_ZIP_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "zip": "application/zip",
}
_TEXT_TYPES = {"txt": "text/plain", "md": "text/markdown", "csv": "text/csv"}


@dataclass(frozen=True, slots=True)
class AttachmentKind:
    content_type: str
    is_image: bool


def _extension(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def clean_attachment_name(raw: str | None) -> str:
    """A display-safe file name: no folders, no control characters, at most 150 characters."""
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(
        ch for ch in unicodedata.normalize("NFC", name) if unicodedata.category(ch)[0] != "C"
    )
    name = re.sub(r"\s+", " ", name).strip(" .")
    if not name:
        name = "file"
    if len(name) > NAME_MAX_LENGTH:
        stem, dot, ext = name.rpartition(".")
        if dot and len(ext) <= 10:
            name = f"{stem[: NAME_MAX_LENGTH - len(ext) - 1]}.{ext}"
        else:
            name = name[:NAME_MAX_LENGTH]
    return name


def detect_attachment(name: str, data: bytes) -> AttachmentKind:
    """Return the attachment's real type, or refuse formats we do not accept."""
    if not data:
        raise ValidationError("The file is empty.", details={"reason": "attachment_empty"})
    if len(data) > ATTACHMENT_MAX_BYTES:
        raise ValidationError(
            "Files can be up to 10 MB.",
            details={"reason": "attachment_too_large", "max_bytes": ATTACHMENT_MAX_BYTES},
        )
    head = data[:16]
    extension = _extension(name)
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return AttachmentKind("image/png", True)
    if head.startswith(b"\xff\xd8\xff"):
        return AttachmentKind("image/jpeg", True)
    if head.startswith((b"GIF87a", b"GIF89a")):
        return AttachmentKind("image/gif", True)
    if head.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return AttachmentKind("image/webp", True)
    if head.startswith(b"%PDF-"):
        return AttachmentKind("application/pdf", False)
    if head.startswith(b"PK\x03\x04") and extension in _ZIP_TYPES:
        return AttachmentKind(_ZIP_TYPES[extension], False)
    if extension in _TEXT_TYPES and b"\x00" not in data:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            return AttachmentKind(_TEXT_TYPES[extension], False)
    raise ValidationError(
        "This kind of file can't be sent. "
        "Try a photo, PDF, Word, PowerPoint, Excel, text or ZIP file.",
        details={"reason": "attachment_type"},
    )
