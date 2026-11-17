"""Bucket des ancrages réel (RustFS, service storage-test) : verrouillage vérifié (ADR-0025).

Le bucket est créé comme en local par `storage_config` (rétention courte ici). Un ancrage écrit
ne se supprime pas ; une réécriture crée une version, l'original reste lisible.
"""

import os
import socket
import uuid

import pytest
from botocore.exceptions import ClientError
from pydantic import SecretStr

from jini.config import Settings
from jini.integrity.storage import S3AnchorStore, s3_client
from jini.integrity.storage_config import configure_bucket

HOST = os.environ.get("JINI_TEST_STORAGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("JINI_TEST_STORAGE_PORT", "59000"))


@pytest.fixture
def settings() -> Settings:
    try:
        with socket.create_connection((HOST, PORT), timeout=2):
            pass
    except OSError:
        if os.environ.get("JINI_REQUIRE_STORAGE") == "1":
            pytest.fail("Stockage de test obligatoire mais injoignable")
        pytest.skip("Stockage de test injoignable")
    return Settings(
        environment="ci",
        anchor_s3_endpoint=f"http://{HOST}:{PORT}",
        anchor_s3_access_key_id=os.environ.get(
            "JINI_ANCHOR_S3_ACCESS_KEY_ID", "changer-moi-ancrages"
        ),
        anchor_s3_secret_access_key=SecretStr(
            os.environ.get("JINI_ANCHOR_S3_SECRET_ACCESS_KEY", "changer-moi-secret-ancrages")
        ),
        anchor_s3_bucket=f"test-{uuid.uuid4().hex[:12]}",
        anchor_retention_days=1,
    )


def test_anchor_cannot_be_deleted_nor_lost(settings: Settings) -> None:
    configure_bucket(settings)
    configure_bucket(settings)  # idempotent
    store = S3AnchorStore(settings)
    key = f"anchors/2026/11/15/{uuid.uuid4()}.json"
    store.put(key, b'{"chains":[]}')
    assert store.keys() == [key]
    assert store.get(key) == b'{"chains":[]}'

    client = s3_client(settings)
    original = client.head_object(Bucket=settings.anchor_s3_bucket, Key=key)["VersionId"]
    with pytest.raises(ClientError) as refused:
        client.delete_object(Bucket=settings.anchor_s3_bucket, Key=key, VersionId=original)
    assert refused.value.response["Error"]["Code"] == "AccessDenied"

    # Réécrire la même clé ne fait pas disparaître l'original (versions conservées).
    client.put_object(Bucket=settings.anchor_s3_bucket, Key=key, Body=b"falsifie")
    kept = client.get_object(Bucket=settings.anchor_s3_bucket, Key=key, VersionId=original)
    assert kept["Body"].read() == b'{"chains":[]}'


def test_bucket_configuration_refused_outside_local_and_ci(settings: Settings) -> None:
    server = settings.model_copy(update={"environment": "production"})
    with pytest.raises(RuntimeError):
        configure_bucket(server)
