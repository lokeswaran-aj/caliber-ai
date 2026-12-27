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
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal
from urllib.parse import quote

from google.api_core.exceptions import Conflict, GoogleAPICallError, NotFound
from google.auth.credentials import AnonymousCredentials
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.cloud import storage
from requests.exceptions import RequestException

_CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
_IAM_SIGNING_SCOPES = frozenset(
    {
        _CLOUD_PLATFORM_SCOPE,
        "https://www.googleapis.com/auth/iam",
    }
)


class StorageError(RuntimeError):
    """Raised when an object storage operation fails unexpectedly."""


class ObjectNotFoundError(StorageError):
    """Raised when attempting to read an object key that does not exist."""


@dataclass(frozen=True, slots=True)
class SignedUploadTarget:
    """Direct upload instruction returned to trusted internal uploaders."""

    url: str
    method: Literal["PUT", "POST"]
    headers: dict[str, str]
    object_key: str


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
                    # Request cloud-platform scope so Cloud Run ADC tokens can both access
                    # GCS and call IAM Credentials SignBlob for V4 signed URLs (the SDK's
                    # default devstorage.* scopes fail SignBlob with 403 insufficient scope).
                    self._client = storage.Client(
                        project=self.project,
                        client_options={"scopes": [_CLOUD_PLATFORM_SCOPE]},
                    )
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

    def _download_range_sync(
        self,
        key: str,
        start: int | None,
        end: int | None,
    ) -> bytes:
        normalized_key = _normalize_key(key)
        blob = self._bucket().blob(normalized_key)
        try:
            return blob.download_as_bytes(
                start=start,
                end=end,
                timeout=self.timeout_sec,
                retry=None,
            )
        except NotFound as exc:
            raise ObjectNotFoundError(
                f"Object '{normalized_key}' not found in '{self.bucket_name}'."
            ) from exc
        except (GoogleAuthError, GoogleAPICallError, RequestException, OSError) as exc:
            raise StorageError(
                f"Failed to download range for '{normalized_key}' from '{self.bucket_name}': {exc}"
            ) from exc

    def _get_object_size_sync(self, key: str) -> int:
        normalized_key = _normalize_key(key)
        blob = self._bucket().blob(normalized_key)
        try:
            blob.reload(timeout=self.timeout_sec, retry=None)
            return int(blob.size or 0)
        except NotFound as exc:
            raise ObjectNotFoundError(
                f"Object '{normalized_key}' not found in '{self.bucket_name}'."
            ) from exc
        except (GoogleAuthError, GoogleAPICallError, RequestException, OSError) as exc:
            raise StorageError(
                f"Failed to inspect '{normalized_key}' in '{self.bucket_name}': {exc}"
            ) from exc

    def _create_signed_upload_url_sync(
        self,
        key: str,
        content_type: str,
        expiration_sec: int,
    ) -> SignedUploadTarget:
        normalized_key = _normalize_key(key)
        if self.api_endpoint:
            encoded_bucket = quote(self.bucket_name, safe="")
            encoded_key = quote(normalized_key, safe="")
            url = (
                f"{self.api_endpoint}/upload/storage/v1/b/{encoded_bucket}/o"
                f"?uploadType=media&name={encoded_key}"
            )
            return SignedUploadTarget(
                url=url,
                method="POST",
                headers={"Content-Type": content_type},
                object_key=normalized_key,
            )

        client = self._get_client()
        blob = client.bucket(self.bucket_name).blob(normalized_key)
        try:
            sign_kwargs: dict[str, object] = {
                "version": "v4",
                "expiration": timedelta(seconds=expiration_sec),
                "method": "PUT",
                "content_type": content_type,
            }
            creds = getattr(client, "_credentials", None)
            # Cloud Run / GCE ADC credentials do not hold a local private key; refresh and sign
            # via the IAM Credentials API (roles/iam.serviceAccountTokenCreator on self).
            if creds is not None and not hasattr(creds, "sign_bytes"):
                signing_creds = creds
                cred_scopes = getattr(signing_creds, "scopes", None)
                if hasattr(signing_creds, "with_scopes") and (
                    not cred_scopes or not _IAM_SIGNING_SCOPES.intersection(cred_scopes)
                ):
                    signing_creds = signing_creds.with_scopes([_CLOUD_PLATFORM_SCOPE])
                signing_creds.refresh(GoogleAuthRequest())
                sa_email = getattr(signing_creds, "service_account_email", None)
                if sa_email and getattr(signing_creds, "token", None):
                    sign_kwargs["service_account_email"] = sa_email
                    sign_kwargs["access_token"] = signing_creds.token
            url = blob.generate_signed_url(**sign_kwargs)
            return SignedUploadTarget(
                url=url,
                method="PUT",
                headers={"Content-Type": content_type},
                object_key=normalized_key,
            )
        except (
            GoogleAuthError,
            GoogleAPICallError,
            RequestException,
            OSError,
            ValueError,
            AttributeError,
        ) as exc:
            raise StorageError(
                f"Failed to sign upload URL for '{normalized_key}' in '{self.bucket_name}': {exc}"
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

    async def download_range(
        self,
        key: str,
        *,
        start: int | None = None,
        end: int | None = None,
    ) -> bytes:
        """Download an inclusive byte range ``[start, end]`` for ``key``."""
        return await asyncio.to_thread(self._download_range_sync, key, start, end)

    async def get_object_size(self, key: str) -> int:
        """Return object byte size for ``key`` or raise ``ObjectNotFoundError``."""
        return await asyncio.to_thread(self._get_object_size_sync, key)

    async def create_signed_upload_url(
        self,
        key: str,
        *,
        content_type: str,
        expiration_sec: int = 900,
    ) -> SignedUploadTarget:
        """Mint a direct GCS V4 signed PUT URL (or emulator media upload URL)."""
        return await asyncio.to_thread(
            self._create_signed_upload_url_sync,
            key,
            content_type,
            expiration_sec,
        )

    async def delete_object(self, key: str) -> bool:
        """Delete ``key``. Returns ``True`` if deleted, ``False`` if already absent."""
        return await asyncio.to_thread(self._delete_object_sync, key)
