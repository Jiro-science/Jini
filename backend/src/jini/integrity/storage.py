"""Bucket des ancrages (ADR-0025) : écrire, lister, lire. Rien d'autre.

Le verrouillage (rétention en mode conformité) est une propriété du bucket, réglée hors de Jini :
chez Cloudflare pour R2, par `jini.integrity.storage_config` en local. Jini n'efface ni ne
modifie jamais un ancrage, et chaque ancrage a une clé neuve.
"""

from typing import TYPE_CHECKING, Protocol

from jini.config import Settings
from jini.storage import StorageNotConfiguredError, make_client

if TYPE_CHECKING:
    from types_boto3_s3 import S3Client

PREFIX = "anchors/"

__all__ = [
    "PREFIX",
    "AnchorStore",
    "MemoryAnchorStore",
    "S3AnchorStore",
    "StorageNotConfiguredError",
]


class AnchorStore(Protocol):
    def put(self, key: str, body: bytes) -> None: ...

    def keys(self) -> list[str]: ...

    def get(self, key: str) -> bytes: ...


def s3_client(settings: Settings) -> "S3Client":
    """Client du bucket des ancrages, avec ses identifiants propres."""
    return make_client(
        settings.anchor_s3_endpoint,
        settings.anchor_s3_region,
        settings.anchor_s3_access_key_id,
        settings.anchor_s3_secret_access_key,
        "JINI_ANCHOR_S3_*",
    )


class S3AnchorStore:
    def __init__(self, settings: Settings) -> None:
        self._client = s3_client(settings)
        self._bucket = settings.anchor_s3_bucket

    def put(self, key: str, body: bytes) -> None:
        self._client.put_object(
            Bucket=self._bucket, Key=key, Body=body, ContentType="application/json"
        )

    def keys(self) -> list[str]:
        found: list[str] = []
        paginator = self._client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self._bucket, Prefix=PREFIX):
            found.extend(item["Key"] for item in page.get("Contents", []))
        return sorted(found)

    def get(self, key: str) -> bytes:
        body: bytes = self._client.get_object(Bucket=self._bucket, Key=key)["Body"].read()
        return body


class MemoryAnchorStore:
    """Bucket en mémoire (tests) : refuse comme le bucket verrouillé de réécrire une clé."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, body: bytes) -> None:
        if key in self.objects:
            raise PermissionError("Ancrage déjà écrit sous cette clé")
        self.objects[key] = body

    def keys(self) -> list[str]:
        return sorted(k for k in self.objects if k.startswith(PREFIX))

    def get(self, key: str) -> bytes:
        return self.objects[key]
