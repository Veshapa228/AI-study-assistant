"""File storage for uploaded documents (ADR 0007)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Protocol
from uuid import UUID

from app.documents.types import DocumentFormat


def avatar_storage_key(user_id: UUID, avatar_id: UUID) -> str:
    """Where a profile picture is kept: under the user's folder, so account deletion removes it."""
    return f"{user_id}/avatar/{avatar_id}.webp"


class FileStorage(Protocol):
    """Stores document files under keys built from IDs, never from user-supplied names."""

    def save(
        self, *, user_id: UUID, document_id: UUID, document_format: DocumentFormat, data: bytes
    ) -> str:
        """Store the file and return its storage key (saved as ``documents.storage_key``)."""
        ...

    def save_attachment(self, *, user_id: UUID, attachment_id: UUID, data: bytes) -> str:
        """Store a message attachment of ``user_id`` and return its storage key."""
        ...

    def save_avatar(self, *, user_id: UUID, avatar_id: UUID, data: bytes) -> str:
        """Store a profile picture (WebP) of ``user_id`` and return its storage key."""
        ...

    def read(self, storage_key: str) -> bytes:
        """Return the contents of a stored file."""
        ...

    def delete(self, storage_key: str) -> None:
        """Delete a stored file; succeeds if the file is already gone."""
        ...

    def delete_all_for_user(self, user_id: UUID) -> None:
        """Delete every file of a user (account deletion, FR-AUTH-6)."""
        ...


class LocalFileStorage:
    """Stores files on the local filesystem as ``<root>/<user_id>/<document_id>.<format>``."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def save(
        self, *, user_id: UUID, document_id: UUID, document_format: DocumentFormat, data: bytes
    ) -> str:
        storage_key = f"{user_id}/{document_id}.{document_format.value}"
        path = self._path(storage_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temporary name first, so a crash never leaves a half-written file behind
        # under the final name.
        temporary = path.with_name(f"{path.name}.partial")
        temporary.write_bytes(data)
        temporary.replace(path)
        return storage_key

    def save_attachment(self, *, user_id: UUID, attachment_id: UUID, data: bytes) -> str:
        # Kept under the sender's folder, so deleting the account removes these files too.
        storage_key = f"{user_id}/attachments/{attachment_id}"
        path = self._path(storage_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.partial")
        temporary.write_bytes(data)
        temporary.replace(path)
        return storage_key

    def save_avatar(self, *, user_id: UUID, avatar_id: UUID, data: bytes) -> str:
        storage_key = avatar_storage_key(user_id, avatar_id)
        path = self._path(storage_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.partial")
        temporary.write_bytes(data)
        temporary.replace(path)
        return storage_key

    def read(self, storage_key: str) -> bytes:
        return self._path(storage_key).read_bytes()

    def delete(self, storage_key: str) -> None:
        self._path(storage_key).unlink(missing_ok=True)

    def delete_all_for_user(self, user_id: UUID) -> None:
        shutil.rmtree(self._path(str(user_id)), ignore_errors=True)

    def _path(self, storage_key: str) -> Path:
        path = (self._root / storage_key).resolve()
        if not path.is_relative_to(self._root):
            raise ValueError("Storage key points outside the storage root")
        return path
