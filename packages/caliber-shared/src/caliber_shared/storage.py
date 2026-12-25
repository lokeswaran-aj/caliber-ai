"""Async GCS-compatible object storage helper (works with fake-gcs-server and real GCS).

Key design invariants:
- Never relies on ``os.environ["STORAGE_EMULATOR_HOST"]``; passes explicit
  ``client_options={"api_endpoint": api_endpoint}`` and ``AnonymousCredentials()``
  when ``api_endpoint`` is configured.
- Always uses ``bucket.blob(key)`` rather than ``bucket.get_blob(key)`` so local
  emulator self-links never redirect to unreachable hostnames/ports.
- Wraps synchronous ``google-cloud-storage`` SDK calls in ``asyncio.to_thread``
  with bounded timeouts and ``retry=None`` so unreachable storage fails fast.
"""

from __future__ import annotations

import asyncio

from google.api_core.exceptions import Conflict, GoogleAPICallError, NotFound
from google.auth.credentials import AnonymousCredentials
from google.auth.exceptions import GoogleAuthError
from google.cloud import storage
from requests.exceptions import RequestException


class StorageError(RuntimeError):
    """Raised when an object storage operation fails unexpectedly."""


class ObjectNotFoundError(StorageError):
    """Raised when attempting to read an object key that does not exist."""


def _normalize_key(key: str) -> str:
    cleaned = key.strip().lstrip("/")
    if not cleaned:
        raise ValueError("Object storage key must be non-empty.")
    return cleaned


class ObjectStorage:
    """Thin async wrapper over Google Cloud Storage / ``fake-gcs-server``."""

    def __init__(
        self,
        bucket_name: str,
        *,
        api_endpoint: str | None = None,
        project: str | None = None,
        timeout_sec: float = 10.0,
        client: storage.Client | None = None,
    ) -> None:
        cleaned_bucket = bucket_name.strip()
        if not cleaned_bucket:
            raise ValueError("bucket_name must be non-empty.")
        if timeout_sec <= 0:
            raise ValueError("timeout_sec must be positive.")

        self.bucket_name = cleaned_bucket
        self.api_endpoint = api_endpoint.strip().rstrip("/") if api_endpoint else None
        self.project = (
            project if project is not None else ("caliber-local" if self.api_endpoint else None)
        )
        self.timeout_sec = timeout_sec
        self._client = client

    def _get_client(self) -> storage.Client:
        if self._client is None:
            try:
                if self.api_endpoint:
                    self._client = storage.Client(
                        project=self.project or "caliber-local",
                        credentials=AnonymousCredentials(),
                        client_options={"api_endpoint": self.api_endpoint},
                    )
                else:
                    self._client = storage.Client(project=self.project)
            except (GoogleAuthError, GoogleAPICallError, RequestException, OSError) as exc:
                raise StorageError(f"Failed to initialize object storage client: {exc}") from exc
        return self._client

    def _bucket(self) -> storage.Bucket:
        return self._get_client().bucket(self.bucket_name)

    def _ensure_bucket_sync(self) -> None:
        client = self._get_client()
        bucket = client.bucket(self.bucket_name)
        try:
            if not bucket.exists(timeout=self.timeout_sec, retry=None):
                try:
                    client.create_bucket(bucket, timeout=self.timeout_sec, retry=None)
                except Conflict:
                    return
        except (GoogleAuthError, GoogleAPICallError, RequestException, OSError) as exc:
            raise StorageError(f"Failed to ensure bucket '{self.bucket_name}': {exc}") from exc

    def _upload_bytes_sync(self, key: str, data: bytes, content_type: str) -> str:
        normalized_key = _normalize_key(key)
        blob = self._bucket().blob(normalized_key)
        try:
            blob.upload_from_string(
                data,
                content_type=content_type,
                timeout=self.timeout_sec,
                retry=None,
            )
            return normalized_key
        except (GoogleAuthError, GoogleAPICallError, RequestException, OSError) as exc:
            raise StorageError(
                f"Failed to upload '{normalized_key}' to '{self.bucket_name}': {exc}"
            ) from exc

    def _download_bytes_sync(self, key: str) -> bytes:
        normalized_key = _normalize_key(key)
        blob = self._bucket().blob(normalized_key)
        try:
            return blob.download_as_bytes(timeout=self.timeout_sec, retry=None)
        except NotFound as exc:
            raise ObjectNotFoundError(
                f"Object '{normalized_key}' not found in '{self.bucket_name}'."
            ) from exc
        except (GoogleAuthError, GoogleAPICallError, RequestException, OSError) as exc:
            raise StorageError(
                f"Failed to download '{normalized_key}' from '{self.bucket_name}': {exc}"
            ) from exc

    def _delete_object_sync(self, key: str) -> bool:
        normalized_key = _normalize_key(key)
        blob = self._bucket().blob(normalized_key)
        try:
            blob.delete(timeout=self.timeout_sec, retry=None)
            return True
        except NotFound:
            return False
        except (GoogleAuthError, GoogleAPICallError, RequestException, OSError) as exc:
            raise StorageError(
                f"Failed to delete '{normalized_key}' from '{self.bucket_name}': {exc}"
            ) from exc

    async def ensure_bucket(self) -> None:
        """Idempotently ensure the configured bucket exists."""
        await asyncio.to_thread(self._ensure_bucket_sync)

    async def upload_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/pdf",
    ) -> str:
        """Upload raw bytes to ``key`` and return the normalized object key."""
        return await asyncio.to_thread(self._upload_bytes_sync, key, data, content_type)

    async def download_bytes(self, key: str) -> bytes:
        """Download raw bytes for ``key`` or raise ``ObjectNotFoundError``."""
        return await asyncio.to_thread(self._download_bytes_sync, key)

    async def delete_object(self, key: str) -> bool:
        """Delete ``key``. Returns ``True`` if deleted, ``False`` if already absent."""
        return await asyncio.to_thread(self._delete_object_sync, key)
