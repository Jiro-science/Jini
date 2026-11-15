"""Sauvegarde et restauration de Jini (#25, SPEC §12.3, D44, ADR-0027).

Un seul fichier, sans dépendance au reste de Jini, pour être lu en entier par qui le lance.

Commandes :
- `backup`  : sauvegarde unique ;
- `serve`   : une sauvegarde chaque jour à `JINI_BACKUP_HOUR_UTC` (service Compose « backup ») ;
- `list`    : sauvegardes présentes dans le bucket ;
- `restore` : restaure une sauvegarde (la plus récente par défaut) dans des bases neuves suffixées
  (`--suffix _restored`, essai de restauration) ou dans les bases vides d'un serveur reconstruit
  (`--suffix ""`). La clé privée « age » est lue sur l'entrée standard, jamais écrite sur disque
  hors du dossier temporaire en mémoire du conteneur.

Contenu d'une sauvegarde : `pg_dump` des bases (rôle `jini_backup`, lecture seule), copie des
ancrages du bucket verrouillé, manifeste (empreintes SHA-256 et nombre de lignes de chaque table).
Le tout est chiffré par `age` pour une clé publique : le serveur ne peut pas relire ses propres
sauvegardes ; la clé privée est dans le coffre de secours (D44).
"""

import argparse
import hashlib
import json
import logging
import os
import signal
import subprocess  # pg_dump, pg_restore, psql et age : chemins fixes, jamais de shell
import sys
import tarfile
import tempfile
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config

logging.basicConfig(
    level=logging.INFO,
    format='{"timestamp": "%(asctime)s", "level": "%(levelname)s", '
    '"logger": "jini.backup", "message": "%(message)s"}',
)
logging.Formatter.converter = time.gmtime
logger = logging.getLogger("jini.backup")

PREFIX = "backups/"
FORMAT_VERSION = 1


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if not value:
        raise SystemExit(f"Variable manquante : {name}")
    return value


def s3(prefix: str) -> Any:
    """Client S3 (R2 sur un serveur, RustFS en local) avec ses identifiants propres."""
    return boto3.client(
        "s3",
        endpoint_url=env(f"{prefix}_ENDPOINT"),
        region_name=os.environ.get(f"{prefix}_REGION", "auto"),
        aws_access_key_id=env(f"{prefix}_ACCESS_KEY_ID"),
        aws_secret_access_key=env(f"{prefix}_SECRET_ACCESS_KEY"),
        config=Config(
            connect_timeout=5,
            read_timeout=120,
            retries={"max_attempts": 3, "mode": "standard"},
            s3={"addressing_style": "path"},
        ),
    )


def databases() -> list[str]:
    return env("JINI_BACKUP_DATABASES", "jini zitadel").split()


def run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
    """Commande sans shell ; erreur explicite (sans mot de passe : il passe par PGPASSWORD)."""
    result = subprocess.run(command, capture_output=True, check=False, **kwargs)  # noqa: S603
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace").strip()[:500]
        raise RuntimeError(f"{command[0]} a échoué ({result.returncode}) : {stderr}")
    return result


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def row_counts(database: str) -> dict[str, int]:
    """Nombre exact de lignes de chaque table : comparé après la restauration."""
    query = (
        "SELECT format('%I.%I', n.nspname, c.relname) FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.relkind IN ('r', 'p') "
        "AND n.nspname NOT IN ('pg_catalog', 'information_schema') ORDER BY 1"
    )
    tables = psql(database, query).split()
    counts = {}
    for table in tables:
        counts[table] = int(psql(database, f"SELECT count(*) FROM {table}"))  # noqa: S608
    return counts


def psql(database: str, query: str) -> str:
    return (
        run(["psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1", "-d", database, "-c", query])
        .stdout.decode()
        .strip()
    )


def backup() -> str:
    recipient = env("JINI_BACKUP_AGE_RECIPIENT")
    if not recipient.startswith("age1"):
        raise SystemExit("JINI_BACKUP_AGE_RECIPIENT : clé publique « age1… » attendue")
    instant = datetime.now(UTC)
    with tempfile.TemporaryDirectory(dir="/tmp") as work:
        folder = Path(work) / "jini-backup"
        folder.mkdir()
        manifest: dict[str, Any] = {
            "format": FORMAT_VERSION,
            "created_at": instant.isoformat(timespec="seconds"),
            "postgres": psql(databases()[0], "SHOW server_version"),
            "databases": {},
            "anchors": [],
        }
        for database in databases():
            dump = folder / f"{database}.dump"
            # Instantané cohérent de chaque base (transaction en lecture seule de pg_dump).
            run(["pg_dump", "-Fc", "--no-password", "-d", database, "-f", str(dump)])
            manifest["databases"][database] = {
                "file": dump.name,
                "sha256": sha256(dump),
                "rows": row_counts(database),
            }
        manifest["anchors"] = copy_anchors(folder / "anchors")
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        archive = Path(work) / "jini-backup.tar"
        with tarfile.open(archive, "w") as tar:
            tar.add(folder, arcname="jini-backup")
        encrypted = Path(work) / "jini-backup.tar.age"
        run(["age", "--encrypt", "-r", recipient, "-o", str(encrypted), str(archive)])
        key = f"{PREFIX}{instant:%Y/%m/%d}/jini-{instant:%Y%m%dT%H%M%SZ}.tar.age"
        s3("JINI_BACKUP_S3").upload_file(str(encrypted), env("JINI_BACKUP_S3_BUCKET"), key)
        size = encrypted.stat().st_size
    logger.info("Sauvegarde envoyée : %s (%d octets)", key, size)
    return key


def copy_anchors(folder: Path) -> list[str]:
    """Copie des ancrages (déjà dans le bucket verrouillé) : la sauvegarde se vérifie seule."""
    if not os.environ.get("JINI_ANCHOR_S3_ENDPOINT"):
        logger.warning("Ancrages non copiés : bucket des ancrages non configuré")
        return []
    client = s3("JINI_ANCHOR_S3")
    bucket = env("JINI_ANCHOR_S3_BUCKET", "jini-anchors")
    folder.mkdir()
    names = []
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="anchors/"):
        for item in page.get("Contents", []):
            name = item["Key"].rsplit("/", 1)[-1]
            body = client.get_object(Bucket=bucket, Key=item["Key"])["Body"].read()
            (folder / name).write_bytes(body)
            names.append(name)
    return sorted(names)


def backup_keys() -> list[str]:
    client = s3("JINI_BACKUP_S3")
    keys: list[str] = []
    for page in client.get_paginator("list_objects_v2").paginate(
        Bucket=env("JINI_BACKUP_S3_BUCKET"), Prefix=PREFIX
    ):
        keys.extend(item["Key"] for item in page.get("Contents", []))
    return sorted(keys)


def extract(archive: Path, destination: Path) -> None:
    """Extraction membre par membre : uniquement des fichiers et dossiers sous « jini-backup/ »,
    sans chemin absolu ni « .. » (en plus du filtre « data » de Python)."""
    with tarfile.open(archive) as tar:
        for member in tar.getmembers():
            parts = Path(member.name).parts
            if (
                not parts
                or parts[0] != "jini-backup"
                or ".." in parts
                or Path(member.name).is_absolute()
                or not (member.isfile() or member.isdir())
            ):
                raise RuntimeError(f"Membre refusé dans la sauvegarde : {member.name!r}")
            tar.extract(member, destination, filter="data")


def restore(key: str | None, suffix: str, identity: str) -> dict[str, Any]:
    if "AGE-SECRET-KEY-" not in identity:
        raise SystemExit("Clé privée « age » attendue sur l'entrée standard")
    key = key or (backup_keys() or [None])[-1]
    if key is None:
        raise SystemExit("Aucune sauvegarde dans le bucket")
    owners = dict(item.split("=") for item in env("JINI_RESTORE_OWNERS").split())
    connect = {
        name: roles.split(",")
        for name, roles in (item.split("=") for item in env("JINI_RESTORE_CONNECT").split())
    }
    with tempfile.TemporaryDirectory(dir="/tmp") as work:
        identity_file = Path(work) / "identity.txt"
        identity_file.write_text(identity, encoding="utf-8")
        identity_file.chmod(0o600)
        encrypted = Path(work) / "backup.tar.age"
        s3("JINI_BACKUP_S3").download_file(env("JINI_BACKUP_S3_BUCKET"), key, str(encrypted))
        archive = Path(work) / "backup.tar"
        run(["age", "--decrypt", "-i", str(identity_file), "-o", str(archive), str(encrypted)])
        identity_file.unlink()
        extract(archive, Path(work))
        folder = Path(work) / "jini-backup"
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        report: dict[str, Any] = {"key": key, "created_at": manifest["created_at"], "databases": {}}
        for database, entry in manifest["databases"].items():
            dump = folder / entry["file"]
            if sha256(dump) != entry["sha256"]:
                raise RuntimeError(f"Empreinte de {dump.name} différente du manifeste")
            target = f"{database}{suffix}"
            if suffix:
                if psql("postgres", f"SELECT 1 FROM pg_database WHERE datname = '{target}'"):  # noqa: S608
                    raise SystemExit(f"La base {target} existe déjà : la supprimer avant l'essai")
                run(["createdb", "--no-password", "-O", owners[database], target])
                run(["pg_restore", "--no-password", "--exit-on-error", "-d", target, str(dump)])
            else:
                # Serveur reconstruit : bases vides créées par l'initialisation, remplacées.
                run(
                    [
                        "pg_restore",
                        "--no-password",
                        "--exit-on-error",
                        "--clean",
                        "--if-exists",
                        "-d",
                        target,
                        str(dump),
                    ]
                )
            for role in connect.get(database, []):
                psql(target, f'GRANT CONNECT ON DATABASE "{target}" TO "{role}"')
            restored = row_counts(target)
            differences = {
                table: (count, restored.get(table))
                for table, count in entry["rows"].items()
                if restored.get(table) != count
            }
            if differences:
                raise RuntimeError(
                    f"Lignes différentes après restauration de {target} : {differences}"
                )
            report["databases"][target] = sum(restored.values())
        report["anchors"] = len(manifest["anchors"])
    logger.info("Restauration vérifiée : %s", json.dumps(report))
    return report


def serve() -> None:
    hour = int(env("JINI_BACKUP_HOUR_UTC", "0"))
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    logger.info("Sauvegarde quotidienne à %02d h UTC", hour)
    while not stop.is_set():
        now = datetime.now(UTC)
        slot = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if slot <= now:
            slot += timedelta(days=1)
        if stop.wait((slot - now).total_seconds()):
            return
        try:
            backup()
        except Exception:
            # Détails dans le journal ; nouvelle tentative le lendemain (surveillance, §12.3).
            logger.exception("Sauvegarde en échec")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sauvegarde et restauration de Jini.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("backup")
    commands.add_parser("serve")
    commands.add_parser("list")
    restore_parser = commands.add_parser("restore")
    restore_parser.add_argument("--key", help="clé de la sauvegarde (la plus récente sinon)")
    restore_parser.add_argument("--suffix", default="_restored", help="suffixe des bases créées")
    args = parser.parse_args(argv)
    if args.command == "backup":
        print(backup())
    elif args.command == "serve":
        serve()
    elif args.command == "list":
        print("\n".join(backup_keys()))
    else:
        print(json.dumps(restore(args.key, args.suffix, sys.stdin.read())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
