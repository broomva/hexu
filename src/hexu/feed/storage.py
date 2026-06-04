"""Storage backends for published audio + feed XML."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Protocol

from hexu.config import Settings


class StorageBackend(Protocol):
    """Abstract storage interface."""

    def put_audio(self, local_path: Path, key: str) -> str:
        """Place the audio file in storage and return a public URL."""
        ...

    def put_feed(self, local_path: Path, key: str) -> str:
        """Place the feed XML in storage and return a public URL."""
        ...


class LocalStorage:
    """Filesystem storage — paths served by the bundled `hexu serve`."""

    def __init__(self, config: Settings) -> None:
        self.config = config
        self.output_dir = config.output_dir
        self.audio_dir = self.output_dir / "audio"
        self.audio_dir.mkdir(parents=True, exist_ok=True)

    def _url(self, key: str) -> str:
        base = self.config.feed_base_url.rstrip("/")
        return f"{base}/{key.lstrip('/')}"

    def put_audio(self, local_path: Path, key: str) -> str:
        dest = self.audio_dir / Path(key).name
        if dest.resolve() != local_path.resolve():
            shutil.copy2(local_path, dest)
        return self._url(f"audio/{dest.name}")

    def put_feed(self, local_path: Path, key: str) -> str:
        # The publisher writes feed.xml directly to output_dir already.
        return self._url(key)


class S3Storage:
    """S3-compatible storage (works with AWS, R2, MinIO)."""

    def __init__(self, config: Settings, *, client: Any | None = None) -> None:
        if not config.s3_bucket:
            raise ValueError("STORAGE_BACKEND=s3 requires S3_BUCKET to be set")
        self.config = config
        self.bucket = config.s3_bucket
        self._client: Any | None = client

    @property
    def client(self) -> Any:
        if self._client is None:
            try:
                import boto3  # type: ignore[import-not-found]
            except ImportError as exc:
                raise RuntimeError(
                    "S3 storage requires `boto3`. Install with `uv pip install -e '.[s3]'`."
                ) from exc
            self._client = boto3.client("s3")
        return self._client

    def _public_url(self, key: str) -> str:
        # Prefer an explicit CDN base if configured; otherwise the AWS public URL.
        base = self.config.feed_base_url.rstrip("/")
        if base:
            return f"{base}/{key.lstrip('/')}"
        return f"https://{self.bucket}.s3.amazonaws.com/{key}"

    def put_audio(self, local_path: Path, key: str) -> str:
        self.client.upload_file(
            str(local_path),
            self.bucket,
            key,
            ExtraArgs={"ContentType": "audio/mpeg", "ACL": "public-read"},
        )
        return self._public_url(key)

    def put_feed(self, local_path: Path, key: str) -> str:
        self.client.upload_file(
            str(local_path),
            self.bucket,
            key,
            ExtraArgs={"ContentType": "application/rss+xml", "ACL": "public-read"},
        )
        return self._public_url(key)


def build_storage(config: Settings) -> StorageBackend:
    """Return the storage backend chosen in config."""
    if config.storage_backend == "s3":
        return S3Storage(config)
    return LocalStorage(config)


__all__ = ["LocalStorage", "S3Storage", "StorageBackend", "build_storage"]
