"""Client S3 commun (R2 sur un serveur, RustFS en local) : ancrages et fichiers (ADR-0025).

Chaque usage a son bucket et ses identifiants ; la signature des requêtes est faite par boto3
(aucune cryptographie maison).
"""

from typing import TYPE_CHECKING

import boto3
from botocore.config import Config
from pydantic import SecretStr

if TYPE_CHECKING:
    # Annotations de types seulement (dépendance de développement).
    from types_boto3_s3 import S3Client


class StorageNotConfiguredError(RuntimeError):
    """Bucket non configuré."""


def make_client(
    endpoint: str | None,
    region: str,
    access_key_id: str | None,
    secret_access_key: SecretStr | None,
    variables: str,
) -> "S3Client":
    """Client S3 : délais courts, peu de reprises, adresses de chemin (R2 et RustFS)."""
    if endpoint is None or access_key_id is None or secret_access_key is None:
        raise StorageNotConfiguredError(f"Bucket non configuré ({variables})")
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key.get_secret_value(),
        config=Config(
            connect_timeout=5,
            read_timeout=30,
            retries={"max_attempts": 3, "mode": "standard"},
            s3={"addressing_style": "path"},
        ),
    )
