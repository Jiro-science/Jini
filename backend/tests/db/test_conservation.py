"""Conservation des données techniques : sessions et demandes de connexion (ADR-0010).

Une session terminée (ou expirée) est conservée 12 mois (réglage), puis supprimée par le rôle de
purge ; une session récente ou en cours n'est jamais touchée.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, text

from jini.config import Settings
from jini.conservation import purger, terminer_sessions_expirees

MAINTENANT = datetime(2027, 11, 9, 12, 0, tzinfo=UTC)


@pytest.fixture
def compte(migrator_engine: Engine) -> Iterator[uuid.UUID]:
    with migrator_engine.begin() as connexion:
        identifiant: uuid.UUID = connexion.execute(
            text("INSERT INTO jini.users (idp_subject) VALUES (:sub) RETURNING id"),
            {"sub": f"conservation-{uuid.uuid4().hex}"},
        ).scalar_one()
    yield identifiant
    with migrator_engine.begin() as connexion:
        connexion.execute(
            text("DELETE FROM jini.sessions WHERE user_id = :id"), {"id": identifiant}
        )
        connexion.execute(text("DELETE FROM jini.users WHERE id = :id"), {"id": identifiant})


@pytest.fixture
def creer_session(migrator_engine: Engine, compte: uuid.UUID) -> Callable[..., uuid.UUID]:
    def creer(
        cree_il_y_a: timedelta,
        vue_il_y_a: timedelta | None = None,
        terminee_il_y_a: timedelta | None = None,
    ) -> uuid.UUID:
        creation = MAINTENANT - cree_il_y_a
        with migrator_engine.begin() as connexion:
            identifiant: uuid.UUID = connexion.execute(
                text(
                    "INSERT INTO jini.sessions (token_hash, csrf_token, user_id, created_at, "
                    "last_seen_at, expires_at, ended_at, end_reason, id_token) VALUES "
                    "(:empreinte, 'c', :compte, :creation, :vue, :expiration, :fin, :raison, "
                    ":id_token) RETURNING id"
                ),
                {
                    "empreinte": uuid.uuid4().bytes * 2,
                    "compte": compte,
                    "creation": creation,
                    "vue": MAINTENANT - (vue_il_y_a or cree_il_y_a),
                    "expiration": creation + timedelta(hours=12),
                    "fin": MAINTENANT - terminee_il_y_a if terminee_il_y_a else None,
                    "raison": "logout" if terminee_il_y_a else None,
                    "id_token": None if terminee_il_y_a else "id-token-de-test",
                },
            ).scalar_one()
        return identifiant

    return creer


def _id_token(migrator_engine: Engine, identifiant: uuid.UUID) -> str | None:
    with migrator_engine.connect() as connexion:
        valeur: str | None = connexion.execute(
            text("SELECT id_token FROM jini.sessions WHERE id = :id"), {"id": identifiant}
        ).scalar_one()
    return valeur


def _etat(migrator_engine: Engine, identifiant: uuid.UUID) -> tuple[str | None, datetime | None]:
    with migrator_engine.connect() as connexion:
        ligne = connexion.execute(
            text("SELECT end_reason, ended_at FROM jini.sessions WHERE id = :id"),
            {"id": identifiant},
        ).one_or_none()
    return (ligne.end_reason, ligne.ended_at) if ligne else ("supprimée", None)


def test_les_sessions_expirees_sont_marquees_terminees(
    settings: Settings,
    app_engine: Engine,
    migrator_engine: Engine,
    creer_session: Callable[..., uuid.UUID],
) -> None:
    inactive = creer_session(timedelta(hours=2), vue_il_y_a=timedelta(minutes=45))
    trop_longue = creer_session(timedelta(hours=13), vue_il_y_a=timedelta(minutes=5))
    active = creer_session(timedelta(hours=1), vue_il_y_a=timedelta(minutes=10))

    terminer_sessions_expirees(app_engine, settings, MAINTENANT)

    # Terminée à l'instant où elle a réellement expiré, pas à l'instant de la tâche.
    assert _etat(migrator_engine, inactive) == (
        "expired",
        MAINTENANT - timedelta(minutes=45) + timedelta(minutes=30),
    )
    assert _etat(migrator_engine, trop_longue) == (
        "expired",
        MAINTENANT - timedelta(hours=13) + timedelta(hours=12),
    )
    assert _etat(migrator_engine, active) == (None, None)
    # Une session terminée ne garde plus l'ID token ; une session en cours, si.
    assert _id_token(migrator_engine, inactive) is None
    assert _id_token(migrator_engine, active) == "id-token-de-test"


def test_les_demandes_de_connexion_abandonnees_perdent_leurs_secrets(
    settings: Settings, app_engine: Engine, migrator_engine: Engine
) -> None:
    etats = {f"etat-{uuid.uuid4().hex}": minutes for minutes in (30, 2)}
    with migrator_engine.begin() as connexion:
        for etat, minutes in etats.items():
            connexion.execute(
                text(
                    "INSERT INTO jini.login_requests (state, nonce, code_verifier, created_at, "
                    "expires_at) VALUES (:etat, 'n', 'v', :creation, "
                    ":creation + interval '10 minutes')"
                ),
                {"etat": etat, "creation": MAINTENANT - timedelta(minutes=minutes)},
            )
    try:
        terminer_sessions_expirees(app_engine, settings, MAINTENANT)

        with migrator_engine.connect() as connexion:
            lignes = connexion.execute(
                text(
                    "SELECT state, nonce, code_verifier FROM jini.login_requests "
                    "WHERE state = ANY(:etats)"
                ),
                {"etats": list(etats)},
            ).all()
        secrets_restants = {
            etats[ligne.state]: (ligne.nonce, ligne.code_verifier) for ligne in lignes
        }
        # Expirée depuis 20 minutes : secrets effacés. Encore valable : intacte.
        assert secrets_restants == {30: (None, None), 2: ("n", "v")}
    finally:
        with migrator_engine.begin() as connexion:
            connexion.execute(
                text("DELETE FROM jini.login_requests WHERE state = ANY(:etats)"),
                {"etats": list(etats)},
            )


def test_la_purge_supprime_seulement_apres_12_mois(
    settings: Settings,
    purge_engine: Engine,
    migrator_engine: Engine,
    creer_session: Callable[..., uuid.UUID],
) -> None:
    ancienne = creer_session(timedelta(days=400), terminee_il_y_a=timedelta(days=370))
    recente = creer_session(timedelta(days=200), terminee_il_y_a=timedelta(days=200))
    expiree_jamais_marquee = creer_session(timedelta(days=380))
    en_cours = creer_session(timedelta(minutes=5))

    bilan = purger(purge_engine, settings, MAINTENANT)

    assert _etat(migrator_engine, ancienne) == ("supprimée", None)
    assert _etat(migrator_engine, expiree_jamais_marquee) == ("supprimée", None)
    assert _etat(migrator_engine, recente)[0] == "logout"
    assert _etat(migrator_engine, en_cours) == (None, None)
    assert bilan["sessions"] >= 2


def test_la_purge_supprime_les_demandes_de_connexion_anciennes(
    settings: Settings, purge_engine: Engine, migrator_engine: Engine
) -> None:
    etats = {f"etat-{uuid.uuid4().hex}": jours for jours in (400, 10)}
    with migrator_engine.begin() as connexion:
        for etat, jours in etats.items():
            connexion.execute(
                text(
                    "INSERT INTO jini.login_requests (state, created_at, expires_at) "
                    "VALUES (:etat, :creation, :creation + interval '10 minutes')"
                ),
                {"etat": etat, "creation": MAINTENANT - timedelta(days=jours)},
            )
    try:
        purger(purge_engine, settings, MAINTENANT)

        with migrator_engine.connect() as connexion:
            restantes = connexion.execute(
                text("SELECT state FROM jini.login_requests WHERE state = ANY(:etats)"),
                {"etats": list(etats)},
            ).scalars()
            assert [etats[e] for e in restantes] == [10]
    finally:
        with migrator_engine.begin() as connexion:
            connexion.execute(
                text("DELETE FROM jini.login_requests WHERE state = ANY(:etats)"),
                {"etats": list(etats)},
            )
