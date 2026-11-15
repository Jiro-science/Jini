"""Bucket des ancrages en local et en CI (RustFS, ADR-0025).

Commande : `python -m jini.integrity.storage_config`.

Crée le bucket des ancrages avec le verrouillage des objets, rétention par défaut en mode conformité
(`JINI_ANCHOR_RETENTION_DAYS`). Idempotent. Refusé hors local et CI : en production, le bucket R2
et son verrou sont posés chez Cloudflare (`deploy/README.md`), jamais par Jini.
"""

import logging
import os
import sys

from botocore.exceptions import ClientError

from jini.config import Settings, get_settings
from jini.integrity.storage import s3_client
from jini.log_config import configure_logging
from jini.storage import make_client

logger = logging.getLogger("jini.integrity")

ALREADY_THERE = {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}


def configure_bucket(settings: Settings) -> None:
    if settings.environment not in ("local", "ci"):
        raise RuntimeError("Bucket des ancrages : configuré chez l'hébergeur hors local et CI")
    client = s3_client(settings)
    bucket = settings.anchor_s3_bucket
    try:
        client.create_bucket(Bucket=bucket, ObjectLockEnabledForBucket=True)
        logger.info("Bucket des ancrages créé")
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") not in ALREADY_THERE:
            raise
    client.put_object_lock_configuration(
        Bucket=bucket,
        ObjectLockConfiguration={
            "ObjectLockEnabled": "Enabled",
            "Rule": {
                "DefaultRetention": {"Mode": "COMPLIANCE", "Days": settings.anchor_retention_days}
            },
        },
    )
    rule = client.get_object_lock_configuration(Bucket=bucket)["ObjectLockConfiguration"]
    retention = rule.get("Rule", {}).get("DefaultRetention", {})
    if retention.get("Mode") != "COMPLIANCE":
        raise RuntimeError("Verrou du bucket des ancrages absent après configuration")
    logger.info("Bucket des ancrages verrouillé (%s jours)", retention.get("Days"))


def configure_files_bucket(settings: Settings, bucket: str | None = None) -> None:
    """Bucket privé sans verrou : fichiers (#21) ; sauvegardes en local (#25, avec le même
    stockage et les mêmes identifiants ; sur un serveur, R2 et Scaleway, ADR-0027)."""
    if settings.environment not in ("local", "ci"):
        raise RuntimeError("Bucket des fichiers : configuré chez l'hébergeur hors local et CI")
    client = make_client(
        settings.files_s3_endpoint,
        settings.files_s3_region,
        settings.files_s3_access_key_id,
        settings.files_s3_secret_access_key,
        "JINI_FILES_S3_*",
    )
    try:
        client.create_bucket(Bucket=bucket or settings.files_s3_bucket)
        logger.info("Bucket privé créé : %s", bucket or settings.files_s3_bucket)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") not in ALREADY_THERE:
            raise


def main() -> int:
    configure_logging()
    settings = get_settings()
    configure_bucket(settings)
    configure_files_bucket(settings)
    configure_files_bucket(settings, os.environ.get("JINI_BACKUP_S3_BUCKET", "jini-backups"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
