"""Cross-platform content-addressed BlobStorage (Windows + POSIX safe, S3-ready interface)."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from typing import Protocol, runtime_checkable

from aidlc.core.exceptions import BlobIntegrityError


@runtime_checkable
class BlobStorage(Protocol):
    """Content-addressed immutable blob storage contract."""

    def put_if_absent(self, data: bytes) -> tuple[str, str]:
        """Store bytes idempotently and return `(sha256, content_uri)`."""
        ...

    def get_verified(self, content_uri: str, expected_sha256: str) -> bytes:
        """Read bytes and verify SHA-256 digest matches `expected_sha256`."""
        ...

    def exists(self, sha256: str) -> bool: ...


class LocalFSBlobStorage:
    """Windows- and POSIX-safe atomic local filesystem blob store.

    Fixes legacy POSIX-only `os.open(dir, O_RDONLY)` bug: uses same-directory
    temp file + `fsync(fd)` + atomic `os.replace()`, and only fsyncs parent
    directory on POSIX systems.
    """

    def __init__(self, root_dir: Path) -> None:
        self._root = root_dir.resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _blob_path(self, sha256: str) -> Path:
        if len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
            raise BlobIntegrityError(f"Invalid SHA-256 digest: {sha256!r}")
        return self._root / sha256[:2] / sha256

    def exists(self, sha256: str) -> bool:
        return self._blob_path(sha256).is_file()

    def put_if_absent(self, data: bytes) -> tuple[str, str]:
        digest = hashlib.sha256(data).hexdigest()
        target = self._blob_path(digest)
        uri = f"blob://sha256/{digest}"
        if target.is_file():
            return digest, uri

        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
            if os.name == "posix":
                dir_fd = os.open(target.parent, os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

        return digest, uri

    def get_verified(self, content_uri: str, expected_sha256: str) -> bytes:
        prefix = "blob://sha256/"
        if not content_uri.startswith(prefix):
            raise BlobIntegrityError(f"Unsupported blob URI: {content_uri!r}")
        uri_digest = content_uri[len(prefix) :]
        if uri_digest != expected_sha256:
            raise BlobIntegrityError(
                f"Blob URI digest '{uri_digest}' does not match expected '{expected_sha256}'"
            )
        target = self._blob_path(expected_sha256)
        if not target.is_file():
            raise BlobIntegrityError(f"Blob not found for digest '{expected_sha256}'")
        data = target.read_bytes()
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected_sha256:
            raise BlobIntegrityError(
                f"Blob corruption detected for '{expected_sha256}': actual digest '{actual}'"
            )
        return data
