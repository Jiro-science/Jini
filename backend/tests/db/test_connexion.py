"""Connexion OIDC via Zitadel, backend en BFF (ticket #11, SPEC §10.2).

Couture 1 : l'API HTTP de bout en bout contre un vrai PostgreSQL ; Zitadel est remplacé par un
fournisseur OIDC simulé qui signe de vrais ID tokens et vérifie PKCE.
"""

import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from joserfc import jwt
from sqlalchemy import Engine, text

from jini.config import Settings
from jini.identity.oidc import FournisseurOidc
from jini.main import create_app

from .oidc_simule import CLIENT_ID, CLIENT_SECRET, ISSUER, FournisseurSimule, autre_cle

APP_URL = "https://jini.test"
COOKIE_SESSION = "__Host-jini_session"
COOKIE_CONNEXION = "__Host-jini_connexion"


class Horloge:
    def __init__(self) -> None:
        self.maintenant = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.maintenant

    def avancer(self, **duree: float) -> None:
        self.maintenant += timedelta(**duree)


@pytest.fixture
def idp() -> FournisseurSimule:
    return FournisseurSimule()


@pytest.fixture
def horloge() -> Horloge:
    return Horloge()


@pytest.fixture
def application(
    settings: Settings, base_a_jour: None, idp: FournisseurSimule, horloge: Horloge, tmp_path: Path
) -> Iterator[Any]:
    fichier_secret = tmp_path / "client_secret"
    fichier_secret.write_text(CLIENT_SECRET + "\n", encoding="utf-8")
    reglages = settings.model_copy(
        update={
            "app_url": APP_URL,
            "oidc_issuer": ISSUER,
            "oidc_client_id": CLIENT_ID,
            "oidc_client_secret_file": fichier_secret,
        }
    )
    app = create_app(
        reglages, fournisseur_oidc=FournisseurOidc(reglages, transport=idp.transport())
    )
    app.state.horloge = horloge
    yield app
    moteur = getattr(app.state, "moteur", None)
    if moteur is not None:
        moteur.dispose()


@pytest.fixture
def client(application: Any) -> TestClient:
    return TestClient(application, base_url=APP_URL, follow_redirects=False)


@pytest.fixture
def creer_compte(migrator_engine: Engine) -> Iterator[Callable[..., str]]:
    """Crée un compte Jini (comme le feront l'initialisation et l'inscription) ; nettoyé ensuite
    par le rôle des migrations, l'application n'ayant pas le droit de supprimer."""
    crees: list[str] = []

    def creer(statut: str = "active") -> str:
        sub = f"zitadel-{uuid.uuid4().hex}"
        with migrator_engine.begin() as connexion:
            connexion.execute(
                text("INSERT INTO jini.users (idp_subject, status) VALUES (:sub, :statut)"),
                {"sub": sub, "statut": statut},
            )
        crees.append(sub)
        return sub

    yield creer
    with migrator_engine.begin() as connexion:
        for sub in crees:
            connexion.execute(
                text(
                    "DELETE FROM jini.sessions WHERE user_id IN "
                    "(SELECT id FROM jini.users WHERE idp_subject = :sub)"
                ),
                {"sub": sub},
            )
            connexion.execute(text("DELETE FROM jini.users WHERE idp_subject = :sub"), {"sub": sub})


def _cookies_poses(reponse: Any) -> dict[str, str]:
    """En-têtes Set-Cookie bruts, par nom de cookie (pour vérifier leurs attributs)."""
    poses = {}
    for entete in reponse.headers.get_list("set-cookie"):
        nom = entete.split("=", 1)[0]
        poses[nom] = entete
    return poses


def _connecter(client: TestClient, idp: FournisseurSimule, sub: str, **autorisation: Any) -> Any:
    """Parcours complet : Jini → Zitadel (simulé) → retour vers Jini ; renvoie le retour."""
    depart = client.get("/api/auth/login")
    assert depart.status_code == 302
    retour = idp.autoriser(depart.headers["location"], sub, **autorisation)
    return client.get("/api/auth/callback", params=retour)


def _connecte(client: TestClient, idp: FournisseurSimule, sub: str) -> str:
    reponse = _connecter(client, idp, sub)
    assert reponse.status_code == 302 and reponse.headers["location"] == "/compte"
    session = client.get("/api/auth/session")
    assert session.status_code == 200
    jeton_csrf: str = session.json()["csrf_token"]
    return jeton_csrf


# --- Accès non authentifié ---


@pytest.mark.parametrize("chemin", ["/api/me", "/api/auth/session"])
def test_acces_non_authentifie_refuse(client: TestClient, chemin: str) -> None:
    reponse = client.get(chemin)

    assert reponse.status_code == 401
    # Rien ne fuit du compte : la réponse ne porte que le message générique.
    assert set(reponse.json()) == {"detail"}


def test_cookie_de_session_inconnu_refuse(client: TestClient) -> None:
    client.cookies.set(COOKIE_SESSION, "jeton-invente")

    assert client.get("/api/me").status_code == 401


# --- Départ vers Zitadel ---


def test_la_connexion_redirige_vers_zitadel_avec_pkce(client: TestClient) -> None:
    reponse = client.get("/api/auth/login")

    assert reponse.status_code == 302
    url = urlsplit(reponse.headers["location"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == f"{ISSUER}/oauth/v2/authorize"
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert q["response_type"] == "code"
    assert q["client_id"] == CLIENT_ID
    assert q["redirect_uri"] == f"{APP_URL}/api/auth/callback"
    assert q["scope"] == "openid"
    assert q["code_challenge_method"] == "S256"
    assert q["ui_locales"] == "fr"
    # Mot de passe et second facteur redemandés à chaque connexion, même avec une session Zitadel.
    assert q["prompt"] == "login"
    assert len(q["code_challenge"]) == 43
    assert len(q["state"]) >= 32 and len(q["nonce"]) >= 32
    # Le navigateur qui part est marqué : seul lui pourra revenir avec ce « state ».
    cookie = _cookies_poses(reponse)[COOKIE_CONNEXION]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    assert "Path=/" in cookie and "Domain" not in cookie


# --- Retour de Zitadel ---


def test_parcours_complet_session_ouverte_sans_jeton_expose(
    client: TestClient, idp: FournisseurSimule, creer_compte: Callable[..., str]
) -> None:
    sub = creer_compte()

    reponse = _connecter(client, idp, sub)

    assert reponse.status_code == 302
    assert reponse.headers["location"] == "/compte"
    cookies = _cookies_poses(reponse)
    session = cookies[COOKIE_SESSION]
    assert "HttpOnly" in session and "Secure" in session and "SameSite=lax" in session
    assert "Path=/" in session and "Domain" not in session
    # Le cookie de connexion a servi : il est retiré.
    assert "Max-Age=0" in cookies[COOKIE_CONNEXION]
    # Aucun jeton de Zitadel n'atteint le navigateur.
    valeur = SimpleCookie(session)[COOKIE_SESSION].value
    assert not valeur.startswith("eyJ") and "jeton-d-acces-simule" not in reponse.text
    # Le code a été échangé avec l'authentification du client et le vérificateur PKCE.
    corps = parse_qs(idp.requetes_jeton[0].content.decode())
    assert "code_verifier" in corps and "client_secret" not in corps

    compte = client.get("/api/me")
    assert compte.status_code == 200
    assert set(compte.json()) == {"connected_at", "session_expires_at", "previous_login_at"}
    assert compte.json()["previous_login_at"] is None


def test_mon_compte_affiche_la_connexion_precedente(
    client: TestClient, idp: FournisseurSimule, horloge: Horloge, creer_compte: Callable[..., str]
) -> None:
    sub = creer_compte()
    _connecte(client, idp, sub)
    premiere = client.get("/api/me").json()["connected_at"]
    horloge.avancer(days=3)
    client.cookies.clear()

    _connecte(client, idp, sub)

    assert client.get("/api/me").json()["previous_login_at"] == premiere


def test_compte_inconnu_de_jini_refuse(client: TestClient, idp: FournisseurSimule) -> None:
    reponse = _connecter(client, idp, "zitadel-inconnu")

    assert reponse.status_code == 302
    assert reponse.headers["location"] == "/connexion?erreur=1"
    assert COOKIE_SESSION not in _cookies_poses(reponse)
    assert client.get("/api/me").status_code == 401


def test_compte_desactive_refuse(
    client: TestClient, idp: FournisseurSimule, creer_compte: Callable[..., str]
) -> None:
    reponse = _connecter(client, idp, creer_compte(statut="disabled"))

    assert reponse.headers["location"] == "/connexion?erreur=1"
    assert client.get("/api/me").status_code == 401


def test_retour_dans_un_autre_navigateur_refuse(
    client: TestClient, application: Any, idp: FournisseurSimule, creer_compte: Callable[..., str]
) -> None:
    """Connexion forcée (login CSRF) : un attaquant fait suivre à sa victime le retour de SA
    propre connexion. Sans le cookie posé au départ, le retour est refusé."""
    depart = client.get("/api/auth/login")
    retour = idp.autoriser(depart.headers["location"], creer_compte())
    victime = TestClient(application, base_url=APP_URL, follow_redirects=False)

    reponse = victime.get("/api/auth/callback", params=retour)

    assert reponse.headers["location"] == "/connexion?erreur=1"
    assert COOKIE_SESSION not in _cookies_poses(reponse)


def test_retour_rejoue_refuse(
    client: TestClient, idp: FournisseurSimule, creer_compte: Callable[..., str]
) -> None:
    depart = client.get("/api/auth/login")
    retour = idp.autoriser(depart.headers["location"], creer_compte())
    assert client.get("/api/auth/callback", params=retour).headers["location"] == "/compte"
    client.cookies.clear()
    client.cookies.set(COOKIE_CONNEXION, retour["state"])

    rejoue = client.get("/api/auth/callback", params=retour)

    assert rejoue.headers["location"] == "/connexion?erreur=1"
    assert COOKIE_SESSION not in _cookies_poses(rejoue)


def test_demande_de_connexion_expiree_refusee(
    client: TestClient, idp: FournisseurSimule, horloge: Horloge, creer_compte: Callable[..., str]
) -> None:
    depart = client.get("/api/auth/login")
    retour = idp.autoriser(depart.headers["location"], creer_compte())
    horloge.avancer(minutes=11)

    reponse = client.get("/api/auth/callback", params=retour)

    assert reponse.headers["location"] == "/connexion?erreur=1"


def test_erreur_renvoyee_par_zitadel(client: TestClient) -> None:
    depart = client.get("/api/auth/login")
    state = parse_qs(urlsplit(depart.headers["location"]).query)["state"][0]

    reponse = client.get("/api/auth/callback", params={"error": "access_denied", "state": state})

    assert reponse.headers["location"] == "/connexion?erreur=1"


FALSIFICATIONS: dict[str, dict[str, Any]] = {
    "autre émetteur": {"claims": {"iss": "https://pirate.test"}},
    "autre destinataire": {"claims": {"aud": ["autre-client"], "azp": "autre-client"}},
    "expiré": {"claims": {"exp": int(time.time()) - 600, "iat": int(time.time()) - 900}},
    "émis dans le futur": {"claims": {"iat": int(time.time()) + 3600}},
    "autre nonce": {"claims": {"nonce": "nonce-rejoue"}},
    "sans sujet": {"claims": {"sub": ""}},
    "signé par une autre clé": {"cle": autre_cle()},
    # Confusion d'algorithme : HS256 avec la clé publique du fournisseur comme secret.
    "algorithme symétrique": {"algorithme": "HS256"},
}


@pytest.mark.parametrize("falsification", FALSIFICATIONS, ids=list(FALSIFICATIONS))
def test_id_token_falsifie_refuse(
    client: TestClient,
    idp: FournisseurSimule,
    creer_compte: Callable[..., str],
    falsification: str,
) -> None:
    reponse = _connecter(client, idp, creer_compte(), **FALSIFICATIONS[falsification])

    assert reponse.headers["location"] == "/connexion?erreur=1"
    assert COOKIE_SESSION not in _cookies_poses(reponse)


# --- Session : CSRF, déconnexion, expiration ---


def test_deconnexion_exige_le_jeton_csrf(
    client: TestClient, idp: FournisseurSimule, creer_compte: Callable[..., str]
) -> None:
    jeton = _connecte(client, idp, creer_compte())

    sans = client.post("/api/auth/logout")
    faux = client.post("/api/auth/logout", headers={"X-CSRF-Token": "faux"})

    assert sans.status_code == 403 and faux.status_code == 403
    assert client.get("/api/me").status_code == 200
    assert jeton


def test_deconnexion_termine_la_session_et_zitadel(
    client: TestClient,
    idp: FournisseurSimule,
    creer_compte: Callable[..., str],
    migrator_engine: Engine,
) -> None:
    sub = creer_compte()
    jeton = _connecte(client, idp, sub)
    ancien_cookie = client.cookies.get(COOKIE_SESSION)

    reponse = client.post("/api/auth/logout", headers={"X-CSRF-Token": jeton})

    assert reponse.status_code == 200
    sortie = urlsplit(reponse.json()["logout_url"])
    assert f"{sortie.scheme}://{sortie.netloc}{sortie.path}" == f"{ISSUER}/oidc/v1/end_session"
    q = {k: v[0] for k, v in parse_qs(sortie.query).items()}
    assert set(q) == {"client_id", "post_logout_redirect_uri", "id_token_hint"}
    assert q["client_id"] == CLIENT_ID and q["post_logout_redirect_uri"] == f"{APP_URL}/"
    # L'ID token désigne la session Zitadel à fermer : c'est bien celui émis pour ce compte.
    assert jwt.decode(q["id_token_hint"], idp.cle).claims["sub"] == sub
    assert "Max-Age=0" in _cookies_poses(reponse)[COOKIE_SESSION]
    # Session terminée : l'ID token n'est plus gardé.
    with migrator_engine.connect() as connexion:
        restant = connexion.execute(
            text(
                "SELECT s.id_token FROM jini.sessions s JOIN jini.users u ON u.id = s.user_id "
                "WHERE u.idp_subject = :sub"
            ),
            {"sub": sub},
        ).scalar_one()
    assert restant is None
    # L'ancien cookie, même rejoué, n'ouvre plus rien.
    client.cookies.set(COOKIE_SESSION, ancien_cookie or "")
    assert client.get("/api/me").status_code == 401


def test_session_expiree_apres_30_minutes_d_inactivite(
    client: TestClient, idp: FournisseurSimule, horloge: Horloge, creer_compte: Callable[..., str]
) -> None:
    _connecte(client, idp, creer_compte())
    horloge.avancer(minutes=29)
    assert client.get("/api/me").status_code == 200

    horloge.avancer(minutes=31)

    assert client.get("/api/me").status_code == 401
    # Terminée : même redevenue « récente », elle ne rouvre pas.
    horloge.avancer(minutes=-31)
    assert client.get("/api/me").status_code == 401


def test_session_expiree_12_heures_apres_la_connexion_meme_active(
    client: TestClient, idp: FournisseurSimule, horloge: Horloge, creer_compte: Callable[..., str]
) -> None:
    _connecte(client, idp, creer_compte())
    for _ in range(35):  # 35 fois 20 min = 11 h 40 d'activité continue
        horloge.avancer(minutes=20)
        assert client.get("/api/me").status_code == 200

    horloge.avancer(minutes=20)

    assert client.get("/api/me").status_code == 401


def test_compte_desactive_apres_connexion_perd_l_acces(
    client: TestClient,
    idp: FournisseurSimule,
    creer_compte: Callable[..., str],
    migrator_engine: Engine,
) -> None:
    sub = creer_compte()
    _connecte(client, idp, sub)
    with migrator_engine.begin() as connexion:
        connexion.execute(
            text("UPDATE jini.users SET status = 'disabled' WHERE idp_subject = :sub"),
            {"sub": sub},
        )

    assert client.get("/api/me").status_code == 401


# --- Ce qui est stocké ---


def test_aucune_donnee_d_authentification_stockee(
    client: TestClient,
    idp: FournisseurSimule,
    creer_compte: Callable[..., str],
    migrator_engine: Engine,
) -> None:
    sub = creer_compte()
    _connecte(client, idp, sub)
    cookie = client.cookies.get(COOKIE_SESSION) or ""

    with migrator_engine.connect() as connexion:
        session = connexion.execute(
            text(
                "SELECT s.token_hash, s.ip_address, s.user_agent, s.amr FROM jini.sessions s "
                "JOIN jini.users u ON u.id = s.user_id WHERE u.idp_subject = :sub"
            ),
            {"sub": sub},
        ).one()
        demandes_ouvertes = connexion.execute(
            text(
                "SELECT count(*) FROM jini.login_requests "
                "WHERE consumed_at IS NOT NULL AND (nonce IS NOT NULL OR code_verifier IS NOT NULL)"
            )
        ).scalar_one()

    # Seule l'empreinte du cookie est en base, jamais sa valeur.
    assert len(session.token_hash) == 32 and cookie.encode() != session.token_hash
    assert session.amr == ["pwd", "mfa", "otp"]
    # Une demande utilisée ne garde ni nonce ni vérificateur PKCE.
    assert demandes_ouvertes == 0
