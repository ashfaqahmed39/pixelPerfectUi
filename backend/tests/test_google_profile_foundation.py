import io
import tarfile

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.db.base import Base
from app.db.models import GoogleBrowserProfile, User
from app.models.schemas import ComparisonOptions, GoogleProfileCredentials
from app.services.google_profile_storage import (
    GoogleProfileStorage,
    StorageEncryptionError,
    UnsafeArchiveError,
    safe_extract_tar,
)


def test_safe_extract_rejects_parent_path(tmp_path):
    archive_path = tmp_path / "unsafe.tar"
    with tarfile.open(archive_path, "w") as archive:
        info = tarfile.TarInfo("../outside.txt")
        payload = b"not allowed"
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))

    destination = tmp_path / "destination"
    with tarfile.open(archive_path, "r") as archive:
        with pytest.raises(UnsafeArchiveError):
            safe_extract_tar(archive, destination)
    assert not (tmp_path / "outside.txt").exists()


def test_persist_refuses_without_encryption_configuration(tmp_path):
    settings = Settings(
        GOOGLE_SESSION_STORAGE_DIR=str(tmp_path / "storage"),
        GOOGLE_SESSION_AGE_RECIPIENT=None,
    )
    source = tmp_path / "source"
    work = tmp_path / "work"
    source.mkdir()
    work.mkdir()

    storage = GoogleProfileStorage(settings=settings)
    with pytest.raises(StorageEncryptionError):
        storage.persist("profile-1", source, work)
    assert not storage.archive_path("profile-1").exists()


def test_profile_model_enforces_unique_user_and_origin():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    user = User(email="user@example.com", password_hash="hash")
    session.add(user)
    session.flush()
    session.add(
        GoogleBrowserProfile(
            user_id=user.id,
            target_origin="https://example.com",
            masked_email="u***@example.com",
        )
    )
    session.commit()
    session.add(
        GoogleBrowserProfile(
            user_id=user.id,
            target_origin="https://example.com",
            masked_email="u***@example.com",
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.close()


def test_credentials_are_hidden_from_repr_and_comparison_accepts_profile_id():
    credentials = GoogleProfileCredentials(email="user@example.com", password="secret")
    assert "user@example.com" not in repr(credentials)
    assert "secret" not in repr(credentials)
    assert ComparisonOptions(google_profile_id="profile-1").google_profile_id == "profile-1"
