"""Unit and live fake-gcs-server emulator tests for caliber_shared.storage."""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from google.api_core.exceptions import Conflict, NotFound, ServiceUnavailable
from google.auth.credentials import AnonymousCredentials
from google.auth.exceptions import DefaultCredentialsError

from caliber_shared.storage import ObjectNotFoundError, ObjectStorage, StorageError


def test_emulator_client_uses_explicit_api_endpoint_without_env_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("STORAGE_EMULATOR_HOST", raising=False)

    with patch("caliber_shared.storage.storage.Client") as mock_client_cls:
        store = ObjectStorage(
            "caliber-test-bucket",
            api_endpoint="http://127.0.0.1:4443/",
        )
        store._get_client()

    mock_client_cls.assert_called_once()
    _, kwargs = mock_client_cls.call_args
    assert kwargs["project"] == "caliber-local"
    assert isinstance(kwargs["credentials"], AnonymousCredentials)
    assert kwargs["client_options"] == {"api_endpoint": "http://127.0.0.1:4443"}
    assert "STORAGE_EMULATOR_HOST" not in os.environ


def test_production_client_defaults_project_to_none_and_maps_auth_error() -> None:
    with patch("caliber_shared.storage.storage.Client") as mock_client_cls:
        store = ObjectStorage("prod-bucket")
        store._get_client()
        mock_client_cls.assert_called_once_with(
            project=None,
            client_options={"scopes": ["https://www.googleapis.com/auth/cloud-platform"]},
        )

    with patch(
        "caliber_shared.storage.storage.Client",
        side_effect=DefaultCredentialsError("missing ADC"),
    ):
        store = ObjectStorage("prod-bucket")
        with pytest.raises(StorageError, match="missing ADC"):
            store._get_client()


async def test_unit_uses_bucket_blob_and_maps_errors_cleanly() -> None:
    mock_client = MagicMock()
    mock_bucket = MagicMock()
    mock_blob = MagicMock()
    mock_client.bucket.return_value = mock_bucket
    mock_bucket.blob.return_value = mock_blob

    store = ObjectStorage("test-bucket", client=mock_client, timeout_sec=5.0)

    # NotFound on delete returns False idempotently.
    mock_blob.delete.side_effect = NotFound("missing")
    deleted = await store.delete_object("resumes/u1/doc1.pdf")
    assert deleted is False
    mock_bucket.blob.assert_called_with("resumes/u1/doc1.pdf")
    mock_bucket.get_blob.assert_not_called()

    # Transient GCS error on delete raises StorageError (not swallowed as False).
    mock_blob.delete.side_effect = ServiceUnavailable("gcs down")
    with pytest.raises(StorageError, match="Failed to delete"):
        await store.delete_object("resumes/u1/doc1.pdf")

    # NotFound on download raises ObjectNotFoundError.
    mock_blob.download_as_bytes.side_effect = NotFound("missing")
    with pytest.raises(ObjectNotFoundError, match="not found"):
        await store.download_bytes("resumes/u1/doc1.pdf")

    # Transient error on download raises StorageError (not ObjectNotFoundError).
    mock_blob.download_as_bytes.side_effect = ServiceUnavailable("timeout")
    with pytest.raises(StorageError) as exc_info:
        await store.download_bytes("resumes/u1/doc1.pdf")
    assert not isinstance(exc_info.value, ObjectNotFoundError)

    # ensure_bucket handles concurrent Conflict cleanly.
    mock_bucket.exists.return_value = False
    mock_client.create_bucket.side_effect = Conflict("already exists")
    await store.ensure_bucket()
    mock_bucket.exists.assert_called_once_with(timeout=5.0, retry=None)
    mock_client.create_bucket.assert_called_once_with(mock_bucket, timeout=5.0, retry=None)


def test_storage_rejects_empty_bucket_or_key() -> None:
    with pytest.raises(ValueError, match="bucket_name"):
        ObjectStorage("   ")

    with pytest.raises(ValueError, match="timeout_sec"):
        ObjectStorage("bucket", timeout_sec=0)


async def test_upload_rejects_empty_key() -> None:
    store = ObjectStorage("bucket", client=MagicMock())
    with pytest.raises(ValueError, match="non-empty"):
        await store.upload_bytes("   ", b"%PDF-1.4")


async def test_create_signed_upload_url_and_get_object_size() -> None:
    # 1. Emulator mode returns direct fake-gcs-server media POST URL.
    emu_store = ObjectStorage(
        "caliber-local-bucket",
        api_endpoint="http://127.0.0.1:4443/",
    )
    target = await emu_store.create_signed_upload_url(
        "recordings/u1/iv1/recording.mp3",
        content_type="audio/mpeg",
    )
    assert target.method == "POST"
    assert target.headers == {"Content-Type": "audio/mpeg"}
    assert target.object_key == "recordings/u1/iv1/recording.mp3"
    assert target.url.startswith(
        "http://127.0.0.1:4443/upload/storage/v1/b/caliber-local-bucket/o?uploadType=media&name="
    )

    # 2. Cloud Run ADC credentials without sign_bytes upgrade devstorage-only scopes
    # to cloud-platform before refreshing and using IAM signBlob parameters.
    class _AdcCreds:
        def __init__(self, scopes: list[str] | None = None) -> None:
            self.scopes = scopes
            self.service_account_email = "api@proj.iam.gserviceaccount.com"
            self.token = "ya29.test-token"
            self.with_scopes_calls: list[list[str]] = []

        def with_scopes(self, scopes: list[str]) -> _AdcCreds:
            self.with_scopes_calls.append(list(scopes))
            upgraded = _AdcCreds(scopes=list(scopes))
            return upgraded

        def refresh(self, _req) -> None:
            self.token = (
                "ya29.refreshed-cloud-platform"
                if self.scopes == ["https://www.googleapis.com/auth/cloud-platform"]
                else "ya29.insufficient-scope"
            )

    narrow_creds = _AdcCreds(scopes=["https://www.googleapis.com/auth/devstorage.full_control"])
    mock_client = MagicMock()
    mock_client._credentials = narrow_creds
    mock_blob = MagicMock()
    mock_blob.generate_signed_url.return_value = "https://storage.googleapis.com/signed-put"
    mock_blob.size = 12_345
    mock_client.bucket.return_value.blob.return_value = mock_blob

    prod_store = ObjectStorage("prod-bucket", client=mock_client)
    prod_target = await prod_store.create_signed_upload_url(
        "recordings/u1/iv1/recording.mp3",
        content_type="audio/mpeg",
        expiration_sec=600,
    )
    assert prod_target.method == "PUT"
    assert prod_target.url == "https://storage.googleapis.com/signed-put"
    assert narrow_creds.with_scopes_calls == [["https://www.googleapis.com/auth/cloud-platform"]]
    sign_kwargs = mock_blob.generate_signed_url.call_args.kwargs
    assert sign_kwargs["service_account_email"] == "api@proj.iam.gserviceaccount.com"
    assert sign_kwargs["access_token"] == "ya29.refreshed-cloud-platform"
    assert sign_kwargs["method"] == "PUT"
    assert sign_kwargs["content_type"] == "audio/mpeg"

    # Credentials already carrying cloud-platform scope are refreshed directly.
    broad_creds = _AdcCreds(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    mock_client._credentials = broad_creds
    await prod_store.create_signed_upload_url(
        "recordings/u1/iv1/recording.mp3",
        content_type="audio/mpeg",
        expiration_sec=600,
    )
    assert broad_creds.with_scopes_calls == []
    assert (
        mock_blob.generate_signed_url.call_args.kwargs["access_token"]
        == "ya29.refreshed-cloud-platform"
    )

    # 3. get_object_size reloads metadata and maps NotFound -> ObjectNotFoundError.
    assert await prod_store.get_object_size("recordings/u1/iv1/recording.mp3") == 12_345
    mock_blob.reload.side_effect = NotFound("missing")
    with pytest.raises(ObjectNotFoundError):
        await prod_store.get_object_size("recordings/u1/iv1/recording.mp3")


@pytest.mark.emulator
async def test_fake_gcs_server_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    # Deliberately unset STORAGE_EMULATOR_HOST to prove api_endpoint alone works.
    monkeypatch.delenv("STORAGE_EMULATOR_HOST", raising=False)

    endpoint = os.getenv("TEST_STORAGE_EMULATOR_HOST", "http://127.0.0.1:4443")
    bucket_name = f"caliber-ai-test-{uuid4().hex[:8]}"
    key = f"resumes/user-1/{uuid4()}.pdf"
    payload = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"

    store = ObjectStorage(bucket_name, api_endpoint=endpoint, timeout_sec=5.0)

    # ensure_bucket is idempotent.
    await store.ensure_bucket()
    await store.ensure_bucket()

    stored_key = await store.upload_bytes(key, payload, content_type="application/pdf")
    assert stored_key == key

    downloaded = await store.download_bytes(key)
    assert downloaded == payload

    assert await store.delete_object(key) is True
    # Second delete must be idempotent and return False.
    assert await store.delete_object(key) is False

    with pytest.raises(ObjectNotFoundError):
        await store.download_bytes(key)
