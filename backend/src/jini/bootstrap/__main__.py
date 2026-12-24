"""Commande d'initialisation (D34, ADR-0022).

    python -m jini.bootstrap <fichier.toml>            contrôle et prévisualisation, sans écrire
    python -m jini.bootstrap <fichier.toml> --execute  exécution

Sur la pile : `docker compose run --rm -v <dossier>:/bootstrap:ro api
python -m jini.bootstrap /bootstrap/<fichier.toml>`. La prévisualisation contient des noms et des
adresses : elle s'affiche à la personne qui lance la commande et ne passe jamais par le journal.
"""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine

from jini.bootstrap.execute import BootstrapRefusedError, execute
from jini.bootstrap.plan import MAX_FILE_BYTES, InvalidPlanError, parse_plan, preview
from jini.config import Settings
from jini.dates import local_day
from jini.identity.zitadel_accounts import ZitadelAccounts
from jini.identity.zitadel_config import ZitadelConfigError
from jini.log_config import configure_logging
from jini.mail import make_sender


def _out(text: str) -> None:
    sys.stdout.write(text + "\n")


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    parser = argparse.ArgumentParser(prog="python -m jini.bootstrap")
    parser.add_argument("file", type=Path, help="fichier d'initialisation (TOML)")
    parser.add_argument("--execute", action="store_true", help="exécuter (sinon : prévisualiser)")
    args = parser.parse_args(argv)

    try:
        with args.file.open("rb") as handle:
            content = handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        _out("Fichier introuvable ou illisible.")
        return 2
    try:
        plan = parse_plan(content, local_day(datetime.now(UTC)))
    except InvalidPlanError as exc:
        _out(str(exc) + " :")
        for error in exc.errors:
            _out(f"  - {error}")
        return 1
    _out(preview(plan))
    if not args.execute:
        _out("\nPrévisualisation seulement : rien n'a été écrit. Relancez avec --execute.")
        return 0

    settings = Settings()
    engine = create_engine(settings.app_database_url(), hide_parameters=True)
    accounts = ZitadelAccounts(settings)
    try:
        outcome = execute(
            plan,
            engine=engine,
            accounts=accounts,
            sender=make_sender(settings),
            clock=lambda: datetime.now(UTC),
        )
    except BootstrapRefusedError:
        _out("\nRefusé : une initialisation en attente ou confirmée existe déjà (RG-35).")
        return 1
    except ZitadelConfigError as exc:
        _out(f"\nÉchec dans Zitadel, rien n'a été écrit dans Jini : {exc}")
        return 1
    finally:
        accounts.close()
        engine.dispose()
    _out(
        f"\nInitialisation {outcome.run_id} exécutée : {outcome.accounts_created} compte(s) "
        f"créé(s), {outcome.accounts_reused} réutilisé(s) ; {outcome.invitations_sent} "
        f"invitation(s) envoyée(s), {outcome.invitations_failed} en échec."
    )
    _out("Les droits restent en attente jusqu'à la confirmation du Président et d'un fondateur.")
    return 0 if outcome.invitations_failed == 0 else 3


if __name__ == "__main__":
    sys.exit(main())
