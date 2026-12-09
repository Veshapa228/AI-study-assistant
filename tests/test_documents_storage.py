"""Tests for the local file storage implementation (ADR 0007)."""

from pathlib import Path
from uuid import UUID

import pytest

from app.documents.storage import LocalFileStorage
from app.documents.types import DocumentFormat

USER_ID = UUID("11111111-1111-4111-8111-111111111111")
DOCUMENT_ID = UUID("22222222-2222-4222-8222-222222222222")


def test_save_read_and_delete(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    payload = b"%PDF-1.4 test"

    key = storage.save(
        user_id=USER_ID, document_id=DOCUMENT_ID, document_format=DocumentFormat.PDF, data=payload
    )

    assert key == f"{USER_ID}/{DOCUMENT_ID}.pdf"
    assert (tmp_path / key).read_bytes() == payload
    assert storage.read(key) == payload
    assert list((tmp_path / str(USER_ID)).iterdir()) == [tmp_path / key]

    storage.delete(key)
    assert not (tmp_path / key).exists()


def test_deleting_a_missing_file_succeeds(tmp_path: Path) -> None:
    LocalFileStorage(tmp_path).delete(f"{USER_ID}/{DOCUMENT_ID}.pdf")


def test_delete_all_for_user_keeps_other_users_files(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    other_user = UUID("33333333-3333-4333-8333-333333333333")
    own_key = storage.save(
        user_id=USER_ID, document_id=DOCUMENT_ID, document_format=DocumentFormat.PDF, data=b"a"
    )
    other_key = storage.save(
        user_id=other_user, document_id=DOCUMENT_ID, document_format=DocumentFormat.PDF, data=b"b"
    )

    storage.delete_all_for_user(USER_ID)
    storage.delete_all_for_user(USER_ID)  # a user without files is not an error

    assert not (tmp_path / own_key).exists()
    assert not (tmp_path / str(USER_ID)).exists()
    assert storage.read(other_key) == b"b"


@pytest.mark.parametrize("key", ["../outside.pdf", f"{USER_ID}/../../outside.pdf"])
def test_keys_outside_the_root_are_refused(tmp_path: Path, key: str) -> None:
    storage = LocalFileStorage(tmp_path / "uploads")
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"must survive")

    with pytest.raises(ValueError, match="outside the storage root"):
        storage.delete(key)
    with pytest.raises(ValueError, match="outside the storage root"):
        storage.read(key)
    assert outside.exists()
