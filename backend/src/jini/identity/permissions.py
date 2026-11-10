"""Permissions des routes : dépendance centralisée, refus par défaut (SPEC §10.3, RG-21, #12).

Chaque route déclare exactement une permission :
- `dependencies=[PUBLIC]` pour une route ouverte à tous (santé, connexion) ;
- `requires(Permission.X)` pour une route qui exige une session valide ET la permission X.
Une route sans déclaration empêche l'application de démarrer (`jini.http.route_check`).

Les droits d'une personne sont la somme de ses qualités actives et de ses fonctions en cours
(RG-01), calculés au ticket #15. D'ici là, toute session valide n'a que les permissions de
base sur son propre compte : tout le reste est refusé.
"""

from collections.abc import Callable
from enum import StrEnum
from typing import Annotated, Any

from fastapi import Depends, HTTPException

from jini.identity.sessions import CurrentSession, current_session, require_csrf

# Attribut posé sur chaque dépendance de déclaration ; lu par jini.http.route_check.
PERMISSION_ATTRIBUTE = "__jini_permission__"
PUBLIC_PERMISSION = "public"
FORBIDDEN = "Accès refusé."


class Permission(StrEnum):
    OWN_ACCOUNT_READ = "own_account.read"
    OWN_SESSION_MANAGE = "own_session.manage"


# Permissions de toute session valide, avant le calcul des droits (#15).
BASE_PERMISSIONS: frozenset[Permission] = frozenset(
    {Permission.OWN_ACCOUNT_READ, Permission.OWN_SESSION_MANAGE}
)


def permissions_for(session: CurrentSession) -> frozenset[Permission]:
    """Permissions de la personne de la session, calculées côté serveur à chaque requête."""
    return BASE_PERMISSIONS


def _declare(dependency: Callable[..., Any], permission: str) -> Callable[..., Any]:
    setattr(dependency, PERMISSION_ATTRIBUTE, permission)
    return dependency


def _public() -> None:
    """Route ouverte à tous, déclarée comme telle."""


PUBLIC = Depends(_declare(_public, PUBLIC_PERMISSION))


def requires(permission: Permission, *, csrf: bool = False) -> Any:
    """Dépendance : session valide (et jeton CSRF si `csrf`), puis permission exigée ; 403
    sinon. Renvoie la session courante."""
    base = require_csrf if csrf else current_session

    def check(session: Annotated[CurrentSession, Depends(base)]) -> CurrentSession:
        if permission not in permissions_for(session):
            raise HTTPException(status_code=403, detail=FORBIDDEN)
        return session

    return Depends(_declare(check, permission))
