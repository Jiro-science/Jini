"""Couture 1 (API HTTP) : socle de sécurité HTTP (ticket #10, SPEC §10.5)."""

import io
import json
import logging
import re
from collections.abc import Callable, Iterator

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from pydantic import BaseModel

from jini.config import Settings
from jini.http.debit import LimiteDebit
from jini.journalisation import configurer_journalisation
from jini.main import create_app


def _client() -> TestClient:
    return TestClient(create_app(Settings()), raise_server_exceptions=False)


def test_les_reponses_de_l_api_portent_les_en_tetes_de_securite() -> None:
    reponse = _client().get("/api/health")

    entetes = reponse.headers
    assert entetes["strict-transport-security"] == "max-age=63072000; includeSubDomains"
    assert entetes["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert entetes["x-content-type-options"] == "nosniff"
    assert entetes["x-frame-options"] == "DENY"
    assert entetes["referrer-policy"] == "no-referrer"
    assert entetes["cross-origin-opener-policy"] == "same-origin"
    assert entetes["cross-origin-resource-policy"] == "same-origin"
    assert entetes["cache-control"] == "no-store"


PIRATE = "https://site-pirate.example"


def test_cors_ferme_aucune_origine_etrangere_autorisee() -> None:
    client = _client()

    pre_vol = client.options(
        "/api/health",
        headers={"Origin": PIRATE, "Access-Control-Request-Method": "POST"},
    )
    lecture = client.get("/api/health", headers={"Origin": PIRATE})

    assert "access-control-allow-origin" not in pre_vol.headers
    assert "access-control-allow-origin" not in lecture.headers


def test_requete_modifiante_d_une_autre_origine_refusee() -> None:
    reponse = _client().post("/api/health", headers={"Origin": PIRATE})

    assert reponse.status_code == 403
    assert reponse.json() == {"detail": "Origine non autorisée."}


def test_requete_modifiante_de_la_meme_origine_acceptee_par_le_controle() -> None:
    client = TestClient(create_app(Settings(app_url="https://app.example.com")))

    reponse = client.post("/api/health", headers={"Origin": "https://app.example.com"})

    # Le contrôle d'origine laisse passer ; la route n'accepte simplement pas POST.
    assert reponse.status_code == 405


DETAIL_INTERNE = "postgresql://jini_app:motdepasse@db/jini"


def _client_avec_routes_de_test() -> TestClient:
    app = create_app(Settings())

    @app.get("/api/essai/boum")
    def boum() -> None:
        raise RuntimeError(f"Connexion impossible à {DETAIL_INTERNE}")

    class Saisie(BaseModel):
        montant: int

    @app.post("/api/essai/saisie")
    def saisie(donnees: Saisie) -> Saisie:
        return donnees

    return TestClient(app, raise_server_exceptions=False)


def test_erreur_inattendue_message_generique_sans_detail_interne(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.ERROR):
        reponse = _client_avec_routes_de_test().get("/api/essai/boum")

    identifiant = reponse.headers["x-request-id"]
    assert reponse.status_code == 500
    assert reponse.json() == {
        "detail": "Erreur interne. Réessayez plus tard.",
        "request_id": identifiant,
    }
    assert DETAIL_INTERNE not in reponse.text
    # Le détail reste dans les journaux internes, rattaché à la même référence.
    erreurs = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert any(getattr(r, "request_id", None) == identifiant and r.exc_info for r in erreurs)


def test_erreur_de_validation_ne_renvoie_pas_la_saisie() -> None:
    saisie_sensible = "900000 XAF salaire de Marie"

    reponse = _client_avec_routes_de_test().post(
        "/api/essai/saisie", json={"montant": saisie_sensible}
    )

    assert reponse.status_code == 422
    assert saisie_sensible not in reponse.text
    assert reponse.json()["detail"] == [
        {"field": "body.montant", "message": "Valeur invalide pour ce champ."}
    ]


def test_chaque_reponse_porte_un_identifiant_de_requete() -> None:
    premiere = _client().get("/api/health").headers["x-request-id"]
    seconde = _client().get("/api/health").headers["x-request-id"]

    assert re.fullmatch(r"[0-9a-f]{32}", premiere)
    assert premiere != seconde


def test_limitation_de_debit_sur_une_route_sensible() -> None:
    maintenant = [1000.0]
    limite = LimiteDebit(maximum=3, fenetre_secondes=60, horloge=lambda: maintenant[0])
    app = create_app(Settings())

    @app.get("/api/essai/sensible", dependencies=[Depends(limite)])
    def sensible() -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(app, client=("203.0.113.7", 50000))
    autre_client = TestClient(app, client=("198.51.100.9", 50000))

    statuts = [client.get("/api/essai/sensible").status_code for _ in range(3)]
    refus = client.get("/api/essai/sensible")

    assert statuts == [200, 200, 200]
    assert refus.status_code == 429
    assert refus.json() == {"detail": "Trop de requêtes. Réessayez plus tard."}
    assert refus.headers["retry-after"] == "60"
    # Chaque client a son propre compteur.
    assert autre_client.get("/api/essai/sensible").status_code == 200
    # Une fois la fenêtre écoulée, le client est de nouveau servi.
    maintenant[0] += 61
    assert client.get("/api/essai/sensible").status_code == 200


def _route_limitee(limite: LimiteDebit) -> Callable[[str], int]:
    """Application avec une route limitée ; renvoie « adresse → statut de la réponse »."""
    app = create_app(Settings())

    @app.get("/api/essai/sensible", dependencies=[Depends(limite)])
    def sensible() -> dict[str, bool]:
        return {"ok": True}

    def appeler(adresse: str) -> int:
        return TestClient(app, client=(adresse, 50000)).get("/api/essai/sensible").status_code

    return appeler


def test_limiteur_purge_d_abord_les_clients_perimes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Une avalanche d'adresses ne remet pas à zéro le compteur d'un client encore actif
    tant que des compteurs périmés suffisent à libérer la place."""
    monkeypatch.setattr("jini.http.debit.CLES_MAX", 3)
    maintenant = [1000.0]
    limite = LimiteDebit(maximum=1, fenetre_secondes=60, horloge=lambda: maintenant[0])
    appeler = _route_limitee(limite)

    # Le client 1 est le plus ancien inscrit mais reste actif ; le client 2 devient périmé.
    assert [appeler("192.0.2.1"), appeler("192.0.2.2")] == [200, 200]
    maintenant[0] += 61
    assert appeler("192.0.2.1") == 200
    assert [appeler("192.0.2.3"), appeler("192.0.2.4")] == [200, 200]
    # Le 4e client a dépassé la borne : seul le client périmé a été retiré, pas le plus ancien.
    assert set(limite._appels) == {"192.0.2.1", "192.0.2.3", "192.0.2.4"}
    # Les clients actifs gardent leur compteur : ils restent limités.
    assert appeler("192.0.2.1") == 429
    assert appeler("192.0.2.4") == 429


def test_limiteur_memoire_bornee_meme_si_tous_les_clients_sont_actifs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("jini.http.debit.CLES_MAX", 3)
    limite = LimiteDebit(maximum=5, fenetre_secondes=60, horloge=lambda: 1000.0)
    appeler = _route_limitee(limite)

    assert all(appeler(f"198.51.100.{i}") == 200 for i in range(1, 11))
    # Aucun compteur n'est périmé : les plus anciens sont retirés, la mémoire reste bornée.
    assert len(limite._appels) == 3
    assert set(limite._appels) == {"198.51.100.8", "198.51.100.9", "198.51.100.10"}


@pytest.fixture
def journaux() -> Iterator[io.StringIO]:
    racine = logging.getLogger()
    avant = (list(racine.handlers), racine.level)
    flux = io.StringIO()
    configurer_journalisation(flux)
    yield flux
    racine.handlers, racine.level = avant[0], avant[1]


def _lignes(flux: io.StringIO) -> list[dict[str, object]]:
    return [json.loads(ligne) for ligne in flux.getvalue().splitlines() if ligne.strip()]


def test_journal_d_acces_structure_sans_parametres_d_url(journaux: io.StringIO) -> None:
    reponse = _client().get("/api/health?jeton=abc123secret")

    acces = [ligne for ligne in _lignes(journaux) if ligne["logger"] == "jini.acces"]
    assert len(acces) == 1
    ligne = acces[0]
    assert ligne["methode"] == "GET"
    assert ligne["chemin"] == "/api/health"
    assert ligne["statut"] == 200
    assert ligne["request_id"] == reponse.headers["x-request-id"]
    assert isinstance(ligne["duree_ms"], int | float)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", str(ligne["horodatage"]))
    assert "abc123secret" not in journaux.getvalue()


def test_les_jetons_sont_masques_dans_les_journaux(journaux: io.StringIO) -> None:
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJlLWZhdXNzZQ"

    logging.getLogger("jini.essai").warning("Authorization: Bearer %s reçu", jwt)
    logging.getLogger("jini.essai").warning("jeton %s", jwt)

    contenu = journaux.getvalue()
    assert jwt not in contenu
    assert contenu.count("[masqué]") == 2


def test_les_secrets_des_traces_d_erreur_sont_masques(journaux: io.StringIO) -> None:
    _client_avec_routes_de_test().get("/api/essai/boum")
    logging.getLogger("jini.essai").warning("connexion password=Tr3sS3cret! et token=abcd1234")

    contenu = journaux.getvalue()
    assert "motdepasse" not in contenu
    assert "Tr3sS3cret!" not in contenu
    assert "abcd1234" not in contenu
    assert "postgresql://[masqué]@db/jini" in contenu


def test_requete_modifiante_inter_sites_refusee_meme_sans_origin() -> None:
    reponse = _client().post("/api/health", headers={"Sec-Fetch-Site": "cross-site"})

    assert reponse.status_code == 403


def test_origine_avec_port_par_defaut_reconnue() -> None:
    client = TestClient(create_app(Settings(app_url="https://app.example.com")))

    reponse = client.post("/api/health", headers={"Origin": "https://APP.example.com:443"})

    assert reponse.status_code == 405
