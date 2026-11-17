"""Bucket des ancrages (ADR-0025) : écrire, lister, lire. Rien d'autre.

Le verrouillage (rétention en mode conformité) est une propriété du bucket, réglée hors de Jini :
chez Cloudflare pour R2, par `jini.integrity.storage_config` en local. Jini n'efface ni ne
modifie jamais un ancrage, et chaque ancrage a une clé neuve.
"""

from typing import TYPE_CHECKING, Protocol

import boto3
from botocore.config import Config

from jini.config import Settings

if TYPE_CHECKING:
    # Annotations de types seulement (dépendance de développement).
    from types_boto3_s3 import S3Client

PREFIX = "anchors/"


class AnchorStore(Protocol):
    def put(self, key: str, body: bytes) -> None: ...

    def keys(self) -> list[str]: ...

    def get(self, key: str) -> bytes: ...


class StorageNotConfiguredError(RuntimeError):
    """Pas de bucket d'ancrage configuré (JINI_ANCHOR_S3_*)."""


def s3_client(settings: Settings) -> "S3Client":
    """Client S3 du bucket des ancrages : identifiants propres, délais courts, peu de reprises."""
    if (
        settings.anchor_s3_endpoint is None
        or settings.anchor_s3_access_key_id is None
        or settings.anchor_s3_secret_access_key is None
    ):
        raise StorageNotConfiguredError("Bucket d'ancrage non configuré (JINI_ANCHOR_S3_*)")
    return boto3.client(
        "s3",
        endpoint_url=settings.anchor_s3_endpoint,
        region_name=settings.anchor_s3_region,
        aws_access_key_id=settings.anchor_s3_access_key_id,
        aws_secret_access_key=settings.anchor_s3_secret_access_key.get_secret_value(),
        config=Config(
            connect_timeout=5,
            read_timeout=15,
            retries={"max_attempts": 3, "mode": "standard"},
            # R2 et RustFS : adresses de chemin (bucket dans le chemin, pas dans le domaine).
            s3={"addressing_style": "path"},
        ),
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
