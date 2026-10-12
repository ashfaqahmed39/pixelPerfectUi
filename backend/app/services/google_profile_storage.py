"""Encrypted filesystem storage for persistent Google browser profiles."""

import os
import re
import shutil
import subprocess
import tarfile
import asyncio
import threading
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Iterator, Optional

from app.config import Settings, get_settings


class GoogleProfileStorageError(RuntimeError):
    """Base error for browser profile storage failures."""


class StorageEncryptionError(GoogleProfileStorageError):
    """Raised when encrypted persistence cannot be used safely."""


class UnsafeArchiveError(GoogleProfileStorageError):
    """Raised when an archive contains an unsafe member."""


_PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_locks_guard = threading.Lock()
_profile_locks: dict[str, threading.RLock] = {}
_operation_locks: dict[str, threading.Lock] = {}

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None


def safe_extract_tar(archive: tarfile.TarFile, destination: Path) -> None:
    """Extract regular files and directories without allowing path traversal."""
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    members = archive.getmembers()

    for member in members:
        member_path = Path(member.name)
        if member_path.is_absolute() or ".." in member_path.parts:
            raise UnsafeArchiveError(f"Unsafe archive path: {member.name}")
        try:
            (destination / member_path).resolve().relative_to(destination)
        except ValueError as exc:
            raise UnsafeArchiveError(f"Unsafe archive path: {member.name}") from exc
        if member.issym() or member.islnk() or not (member.isdir() or member.isfile()):
            raise UnsafeArchiveError(f"Unsupported archive member: {member.name}")

    archive.extractall(destination, members=members)


class GoogleProfileStorage:
    """Persist profile directories as atomically replaced age-encrypted tar archives."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        storage_dir: Optional[Path] = None,
    ) -> None:
        self.settings = settings or get_settings()
        configured_dir = storage_dir or Path(self.settings.GOOGLE_SESSION_STORAGE_DIR)
        self.storage_dir = configured_dir.expanduser().resolve()
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._chmod(self.storage_dir, 0o700)
        self.lock_dir = self.storage_dir / ".locks"
        self.lock_dir.mkdir(mode=0o700, exist_ok=True)

    @staticmethod
    def _chmod(path: Path, mode: int) -> None:
        try:
            path.chmod(mode)
        except OSError:
            pass

    @staticmethod
    def _validate_profile_id(profile_id: str) -> str:
        if not _PROFILE_ID_RE.fullmatch(profile_id):
            raise ValueError("profile_id must contain only letters, numbers, '_' or '-'")
        return profile_id

    def _profile_dir(self, profile_id: str) -> Path:
        profile_id = self._validate_profile_id(profile_id)
        profile_dir = (self.storage_dir / profile_id).resolve()
        try:
            profile_dir.relative_to(self.storage_dir)
        except ValueError as exc:
            raise ValueError("profile_id resolves outside the storage directory") from exc
        return profile_dir

    def archive_path(self, profile_id: str) -> Path:
        return self._profile_dir(profile_id) / "profile.tar.age"

    @contextmanager
    def lock(self, profile_id: str) -> Iterator[None]:
        profile_id = self._validate_profile_id(profile_id)
        with _locks_guard:
            profile_lock = _profile_locks.setdefault(profile_id, threading.RLock())
        with profile_lock:
            yield

    def _acquire_operation_lock(self, profile_id: str):
        profile_id = self._validate_profile_id(profile_id)
        if fcntl is not None:
            lock_file = open(self.lock_dir / f"{profile_id}.lock", "a+b")
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            return lock_file
        with _locks_guard:
            fallback = _operation_locks.setdefault(profile_id, threading.Lock())
        fallback.acquire()
        return fallback

    @staticmethod
    def _release_operation_lock(handle) -> None:
        if fcntl is not None:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            finally:
                handle.close()
        else:  # pragma: no cover - Windows fallback
            handle.release()

    @asynccontextmanager
    async def operation_lock(self, profile_id: str):
        """Serialize a full restore/use/persist or delete lifecycle across processes."""
        handle = await asyncio.to_thread(self._acquire_operation_lock, profile_id)
        try:
            yield
        finally:
            await asyncio.to_thread(self._release_operation_lock, handle)

    @staticmethod
    def _age_executable() -> str:
        executable = shutil.which("age")
        if not executable:
            raise StorageEncryptionError("age encryption is unavailable; refusing persistence")
        return executable

    def _recipient(self) -> str:
        recipient = (self.settings.GOOGLE_SESSION_AGE_RECIPIENT or "").strip()
        if not recipient:
            raise StorageEncryptionError(
                "GOOGLE_SESSION_AGE_RECIPIENT is not configured; refusing persistence"
            )
        return recipient

    def _identity_file(self) -> Path:
        configured = (self.settings.GOOGLE_SESSION_AGE_KEY_FILE or "").strip()
        if not configured:
            raise StorageEncryptionError("GOOGLE_SESSION_AGE_KEY_FILE is required to restore profiles")
        key_file = Path(configured).expanduser().resolve()
        if not key_file.is_file():
            raise StorageEncryptionError("Configured age identity key file does not exist")
        return key_file

    def persist(self, profile_id: str, source_dir: Path, work_dir: Path) -> Path:
        """Archive and encrypt source_dir; the caller owns source_dir and work_dir cleanup."""
        source_dir = Path(source_dir).resolve()
        work_dir = Path(work_dir).resolve()
        if not source_dir.is_dir() or not work_dir.is_dir():
            raise ValueError("source_dir and work_dir must be existing directories")

        age = self._age_executable()
        recipient = self._recipient()
        tar_path = work_dir / f"{profile_id}.tar"

        with self.lock(profile_id):
            profile_dir = self._profile_dir(profile_id)
            profile_dir.mkdir(parents=True, exist_ok=True)
            self._chmod(profile_dir, 0o700)
            final_path = self.archive_path(profile_id)
            encrypted_temp = profile_dir / ".profile.tar.age.tmp"
            try:
                with tarfile.open(tar_path, "w", dereference=True) as archive:
                    archive.add(source_dir, arcname=".", recursive=True)
                subprocess.run(
                    [age, "--recipient", recipient, "--output", str(encrypted_temp), str(tar_path)],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                self._chmod(encrypted_temp, 0o600)
                os.replace(encrypted_temp, final_path)
            except subprocess.CalledProcessError as exc:
                raise StorageEncryptionError(f"age encryption failed: {exc.stderr.strip()}") from exc
            finally:
                tar_path.unlink(missing_ok=True)
                encrypted_temp.unlink(missing_ok=True)
            self._chmod(final_path, 0o600)
            return final_path

    def restore(self, profile_id: str, destination_dir: Path, work_dir: Path) -> Path:
        """Decrypt and extract a profile; the caller owns destination/work cleanup."""
        destination_dir = Path(destination_dir).resolve()
        work_dir = Path(work_dir).resolve()
        if not destination_dir.is_dir() or not work_dir.is_dir():
            raise ValueError("destination_dir and work_dir must be existing directories")

        age = self._age_executable()
        identity_file = self._identity_file()
        decrypted_tar = work_dir / f"{profile_id}.tar"

        with self.lock(profile_id):
            encrypted_archive = self.archive_path(profile_id)
            if not encrypted_archive.is_file():
                raise FileNotFoundError(f"No stored profile for {profile_id}")
            try:
                subprocess.run(
                    [
                        age,
                        "--decrypt",
                        "--identity",
                        str(identity_file),
                        "--output",
                        str(decrypted_tar),
                        str(encrypted_archive),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                with tarfile.open(decrypted_tar, "r") as archive:
                    safe_extract_tar(archive, destination_dir)
            except subprocess.CalledProcessError as exc:
                raise StorageEncryptionError(f"age decryption failed: {exc.stderr.strip()}") from exc
            finally:
                decrypted_tar.unlink(missing_ok=True)
        return destination_dir

    def delete(self, profile_id: str) -> bool:
        """Delete a stored encrypted profile archive if present."""
        with self.lock(profile_id):
            profile_dir = self._profile_dir(profile_id)
            if not profile_dir.exists():
                return False
            shutil.rmtree(profile_dir)
            return True
