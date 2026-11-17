"""Bucket des ancrages en local et en CI (RustFS, ADR-0025).

Commande : `python -m jini.integrity.storage_config`.

Crée le bucket avec le verrouillage des objets, rétention par défaut en mode conformité
(`JINI_ANCHOR_RETENTION_DAYS`). Idempotent. Refusé hors local et CI : en production, le bucket R2
et son verrou sont posés chez Cloudflare (`deploy/README.md`), jamais par Jini.
"""

import logging
import sys

from botocore.exceptions import ClientError

from jini.config import Settings, get_settings
from jini.integrity.storage import s3_client
from jini.log_config import configure_logging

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


def main() -> int:
    configure_logging()
    configure_bucket(get_settings())
    return 0


if __name__ == "__main__":
    sys.exit(main())
