"""Bucket privé des fichiers (SPEC §4.7) : écrire et lire, sous une clé régénérée."""

from typing import Protocol

from jini.config import Settings
from jini.storage import make_client


class FileStore(Protocol):
    def put(self, key: str, body: bytes, media_type: str) -> None: ...

    def get(self, key: str) -> bytes: ...


class S3FileStore:
    def __init__(self, settings: Settings) -> None:
        self._client = make_client(
            settings.files_s3_endpoint,
            settings.files_s3_region,
            settings.files_s3_access_key_id,
            settings.files_s3_secret_access_key,
            "JINI_FILES_S3_*",
        )
        self._bucket = settings.files_s3_bucket

    def put(self, key: str, body: bytes, media_type: str) -> None:
        self._client.put_object(Bucket=self._bucket, Key=key, Body=body, ContentType=media_type)

    def get(self, key: str) -> bytes:
        body: bytes = self._client.get_object(Bucket=self._bucket, Key=key)["Body"].read()
        return body


class MemoryFileStore:
    """Bucket en mémoire (tests)."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, body: bytes, media_type: str) -> None:
        self.objects[key] = body

    def get(self, key: str) -> bytes:
        return self.objects[key]
