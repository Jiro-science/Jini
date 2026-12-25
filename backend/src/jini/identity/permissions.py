"""Permissions des routes : dépendance centralisée, refus par défaut (SPEC §10.3, RG-21, #12).

Chaque route déclare exactement une permission :
- `dependencies=[PUBLIC]` pour une route ouverte à tous (santé, connexion) ;
- `requires(Permission.X)` pour une route qui exige une session valide ET la permission X.
Une route sans déclaration empêche l'application de démarrer (`jini.http.route_check`).

Les droits d'une personne sont la somme de ses qualités actives et de ses fonctions en cours
(RG-01), calculés à chaque requête (#15) : une permission absente de ROLE_PERMISSIONS n'est
jamais accordée. RG-02 (au moins une action effective) s'appliquera au lot 2 (ADR-0018).

Authentification forte (D25, ADR-0014, ADR-0019), vérifiée à chaque requête sur les claims de
l'ID token gardés dans la session :
- un rôle sensible sans passkey (`user` absent de `amr`) ne garde que les permissions de base
  (son compte, sa session) : 403 `passkey_required` ailleurs ;
- un rôle sensible qui n'a pas encore deux passkeys enregistrées (D19, ADR-0023), ou dont le
  nombre est inconnu, ne garde aussi que les permissions de base : 403 `second_passkey_required` ;
- une action sensible (`requires(..., recent_auth=True)`) exige une authentification avec second
  facteur (`mfa` dans `amr`) datant de moins de 15 minutes (`auth_time`) : 403
  `reauthentication_required` sinon.
"""

import logging
import uuid
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from jini.bootstrap.status import confirmed_runs
from jini.capital.holdings import effective_shares_of
from jini.config import Settings
from jini.db import reading
from jini.db.session import db_session
from jini.identity.models import CapacityAssignment, FunctionAssignment, RoleRightChange
from jini.identity.passkeys import REQUIRED_PASSKEYS
from jini.identity.roles import SENSITIVE_ROLES, Capacity, Function
from jini.identity.sessions import CurrentSession, current_session, now, require_csrf

# Attribut posé sur chaque dépendance de déclaration ; lu par jini.http.route_check.
PERMISSION_ATTRIBUTE = "__jini_permission__"
PUBLIC_PERMISSION = "public"
FORBIDDEN = "Accès refusé."

logger = logging.getLogger("jini.security")

# Valeurs réelles de `amr` émises par Zitadel, relevées le 10 novembre 2026 (ADR-0019) :
# passkey seule ["user", "mfa"], mot de passe puis passkey ["pwd", "user", "mfa"], mot de passe
# et TOTP ["pwd", "otp", "mfa"]. `user` = présence vérifiée sur un authentificateur WebAuthn.
PASSKEY_AMR = "user"
SECOND_FACTOR_AMR = "mfa"


class Permission(StrEnum):
    OWN_ACCOUNT_READ = "own_account.read"
    OWN_SESSION_MANAGE = "own_session.manage"
    DECISIONS_READ = "decisions.read"
    DECISIONS_RECORD = "decisions.record"
    EMPLOYEES_REGISTER = "employees.register"
    DIRECTORY_READ = "directory.read"
    DEPARTMENTS_MANAGE = "departments.manage"
    # Confirmer ou contester l'initialisation : la règle (`policies`) décide qui (ADR-0022).
    BOOTSTRAP_REVIEW = "bootstrap.review"
    # Téléverser un justificatif et lire les siens (SPEC §4.7, #21) ; le périmètre (ses propres
    # fichiers) est vérifié par la route.
    FILES_UPLOAD = "files.upload"
    FILES_READ_OWN = "files.read_own"
    # Capital (SPEC §3.2, §5.2, #84) : la répartition et ses propres lignes pour tout associé ;
    # le registre en détail pour les fondateurs, le Président et la finance. Qui propose, valide
    # ou s'oppose à un mouvement donné est décidé par `policies.capital`.
    CAPITAL_READ_OWN = "capital.read_own"
    CAPITAL_READ = "capital.read"
    CAPITAL_PROPOSE = "capital.propose"
    CAPITAL_VALIDATE = "capital.validate"
    CAPITAL_OPPOSE = "capital.oppose"
    SHAREHOLDERS_REGISTER = "shareholders.register"
    # Dépenses (§6.C) : saisir les siennes ; valider selon `policies.expenses` ; tout lire ;
    # gérer les catégories.
    # Recettes (§6.C) : la finance saisit ; Président, finance et fondateurs lisent.
    REVENUES_READ = "revenues.read"
    REVENUES_RECORD = "revenues.record"
    # Associé extérieur (RG-17, ADR-0032) : totaux et grosses dépenses approuvées seulement.
    EXPENSES_SUMMARY = "expenses.summary"
    EXPENSES_READ = "expenses.read"
    EXPENSES_SUBMIT = "expenses.submit"
    EXPENSES_VALIDATE = "expenses.validate"
    EXPENSES_READ_ALL = "expenses.read_all"
    EXPENSES_CATEGORIES_MANAGE = "expenses.categories_manage"
    # Marquer payée ou annuler une dépense approuvée (finance, SPEC §3.2, §6.C).
    EXPENSES_PAY = "expenses.pay"
    # Son propre moyen de remboursement (RIB ou mobile money), saisi par l'employé.
    PAYOUT_OWN = "payout.own"
    # Le moyen de remboursement complet de l'auteur d'une note de frais (finance seule).
    PAYOUT_READ = "payout.read"
    # Engagements récurrents (§6.D) : ses engagements (référent), tous, et leur gestion.
    COMMITMENTS_LIST = "commitments.list"
    COMMITMENTS_READ_ALL = "commitments.read_all"
    COMMITMENTS_MANAGE = "commitments.manage"
    # Budgets mensuels par pôle (§6.C) : ses pôles (responsable), tous, et leur saisie.
    BUDGETS_READ = "budgets.read"
    BUDGETS_READ_ALL = "budgets.read_all"
    BUDGETS_MANAGE = "budgets.manage"
    # Prêts à l'entreprise (§6.B) : tous les voir ; les enregistrer (finance).
    LOANS_READ = "loans.read"
    LOANS_MANAGE = "loans.manage"
    # Valider la méthode d'intérêts d'un prêt (Président ; la règle décide qui).
    LOANS_INTEREST_REVIEW = "loans.interest_review"
    # Programmes d'investissement et levées (§6.B) : les créer.
    CAPITAL_PROGRAMS_MANAGE = "capital.programs_manage"
    # Export Excel chiffré du registre (§6.B) : fondateurs seulement.
    CAPITAL_EXPORT = "capital.export"
    # Réglages courants (§7.2, RG-18) : les voir ; les changer (Président seul).
    SETTINGS_READ = "settings.read"
    SETTINGS_MANAGE = "settings.manage"
    # Rapport mensuel (§6.C) : associés, fondateurs, Président, finance.
    MONTHLY_REPORT_READ = "monthly_report.read"
    # Départ d'un collaborateur (#24) : le Président clôt le compte.
    PEOPLE_OFFBOARD = "people.offboard"
    # Patrimoine (§6.E) : toute session ; le réglage `asset_managers` et `policies.assets`
    # décident qui déclare et qui gère, le périmètre est filtré par la route.
    ASSETS_USE = "assets.use"
    # Objectifs (§6.G) : toute session ; la confidentialité et `policies.objectives` décident.
    OBJECTIVES_USE = "objectives.use"
    # Coffre-fort (§6.F) : toute session ; `policies.vault` décide qui voit et qui ajoute.
    VAULT_USE = "vault.use"
    # Signature (§6.H) : toute session voit et signe ce qui lui est adressé ; envoyer une demande
    # de signature (Président et finance par défaut, réglable par décision, ADR-0044).
    SIGNATURES_USE = "signatures.use"
    SIGNATURES_SEND = "signatures.send"
    # Modèles de documents (§6.H) : créer un document, déposer une version d'un modèle ; la
    # valider revient au Président (vérifié par la route).
    TEMPLATES_USE = "templates.use"
    TEMPLATES_VALIDATE = "templates.validate"
    # Paie (§6.J, RG-25) : ses propres fiches pour toute session ; la préparer, la déposer et
    # voir celles de tous : le Président et la finance, et personne d'autre.
    PAYSLIPS_READ_OWN = "payslips.read_own"
    PAYROLL_MANAGE = "payroll.manage"
    # Masse salariale totale et par pôle, jamais par personne (SPEC §3.3, porteur 20/12/2026) :
    # fondateurs, associés, Président et finance.
    PAYROLL_MASS_READ = "payroll.mass_read"
    # Partenaires (§6.I) : direction, fondateurs et employés ; `policies.partners` filtre par
    # pôle et décide qui crée, qui change le statut. Pas l'associé extérieur.
    PARTNERS_USE = "partners.use"
    # Débloquer une personne qui a perdu ses facteurs (ADR-0052) : Président et fondateurs.
    FACTOR_RESETS_USE = "factor_resets.use"
    # Messagerie (§6.L) : toute personne qui a un rôle en cours ; `policies.messaging` décide à
    # qui elle écrit et ce qu'elle lit. Pas une permission de base : un rôle sensible sans
    # passkey n'ouvre pas ses conversations.
    MESSAGING_USE = "messaging.use"
    # Administrateur technique (ADR-0062) : aider les comptes, tenir les équipes communes manuelles
    # sans les lire, et les deux réglages techniques. Jamais accordés à un autre rôle.
    ACCOUNTS_SUPPORT = "accounts.support"
    TEAMS_ADMINISTER = "messaging.teams_administer"
    SETTINGS_TECHNICAL = "settings.technical"


# Droits propres à l'administrateur technique, hors du réglage des droits par rôle.
TECHNICAL_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.EMPLOYEES_REGISTER,
        Permission.ACCOUNTS_SUPPORT,
        Permission.TEAMS_ADMINISTER,
        Permission.SETTINGS_TECHNICAL,
    }
)


# Permissions de toute session valide : son propre compte, l'annuaire et l'organigramme
# (SPEC §6.A, #20 : chacun les consulte), et la page de l'initialisation, dont le périmètre est
# contrôlé par `policies` (seuls le Président et les fondateurs du fichier la voient, ADR-0022),
# et ses propres justificatifs (#21 : chacun en téléverse ; il ne lit que les siens).
BASE_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.OWN_ACCOUNT_READ,
        Permission.OWN_SESSION_MANAGE,
        Permission.DIRECTORY_READ,
        Permission.BOOTSTRAP_REVIEW,
        Permission.FILES_UPLOAD,
        Permission.FILES_READ_OWN,
        Permission.ASSETS_USE,
        Permission.OBJECTIVES_USE,
        Permission.VAULT_USE,
        Permission.SIGNATURES_USE,
        Permission.PAYSLIPS_READ_OWN,
    }
)

# Permissions ouvertes par chaque fonction en cours ou qualité active (SPEC §3.2). Inscrire une
# décision n'ouvre que le droit de la proposer : qui inscrit quoi est décidé par `policies`.
ROLE_PERMISSIONS: Mapping[Function | Capacity, frozenset[Permission]] = {
    # Le Président crée, renomme et désactive les pôles (#20).
    Function.PRESIDENT: frozenset(
        {
            Permission.MESSAGING_USE,
            Permission.PARTNERS_USE,
            Permission.FACTOR_RESETS_USE,
            Permission.TEMPLATES_USE,
            Permission.TEMPLATES_VALIDATE,
            Permission.PAYROLL_MANAGE,
            Permission.PAYROLL_MASS_READ,
            Permission.SIGNATURES_SEND,
            Permission.DECISIONS_READ,
            Permission.DECISIONS_RECORD,
            Permission.DEPARTMENTS_MANAGE,
            Permission.CAPITAL_READ_OWN,
            Permission.CAPITAL_READ,
            Permission.CAPITAL_PROPOSE,
            Permission.CAPITAL_VALIDATE,
            Permission.SHAREHOLDERS_REGISTER,
            Permission.EXPENSES_READ,
            Permission.EXPENSES_SUBMIT,
            Permission.PAYOUT_OWN,
            Permission.EXPENSES_VALIDATE,
            Permission.EXPENSES_READ_ALL,
            Permission.EXPENSES_CATEGORIES_MANAGE,
            Permission.COMMITMENTS_LIST,
            Permission.COMMITMENTS_READ_ALL,
            Permission.COMMITMENTS_MANAGE,
            Permission.BUDGETS_READ,
            Permission.BUDGETS_READ_ALL,
            Permission.BUDGETS_MANAGE,
            Permission.LOANS_READ,
            Permission.CAPITAL_PROGRAMS_MANAGE,
            Permission.REVENUES_READ,
            Permission.SETTINGS_READ,
            Permission.SETTINGS_MANAGE,
            Permission.LOANS_INTEREST_REVIEW,
            Permission.MONTHLY_REPORT_READ,
            Permission.PEOPLE_OFFBOARD,
        }
    ),
    Function.FINANCE: frozenset(
        {
            Permission.MESSAGING_USE,
            Permission.PARTNERS_USE,
            Permission.TEMPLATES_USE,
            Permission.PAYROLL_MANAGE,
            Permission.PAYROLL_MASS_READ,
            Permission.SIGNATURES_SEND,
            Permission.DECISIONS_READ,
            Permission.DECISIONS_RECORD,
            Permission.CAPITAL_READ_OWN,
            Permission.CAPITAL_READ,
            Permission.CAPITAL_PROPOSE,
            Permission.CAPITAL_VALIDATE,
            Permission.SHAREHOLDERS_REGISTER,
            Permission.EXPENSES_READ,
            Permission.EXPENSES_SUBMIT,
            Permission.PAYOUT_OWN,
            Permission.EXPENSES_VALIDATE,
            Permission.EXPENSES_READ_ALL,
            Permission.EXPENSES_CATEGORIES_MANAGE,
            Permission.COMMITMENTS_LIST,
            Permission.COMMITMENTS_READ_ALL,
            Permission.COMMITMENTS_MANAGE,
            Permission.BUDGETS_READ,
            Permission.BUDGETS_READ_ALL,
            Permission.BUDGETS_MANAGE,
            Permission.LOANS_READ,
            Permission.LOANS_MANAGE,
            Permission.CAPITAL_PROGRAMS_MANAGE,
            Permission.EXPENSES_PAY,
            Permission.PAYOUT_READ,
            Permission.REVENUES_READ,
            Permission.REVENUES_RECORD,
            Permission.SETTINGS_READ,
            Permission.MONTHLY_REPORT_READ,
        }
    ),
    # Saisir ses dépenses ; le responsable valide celles de son pôle (§3.2, §5.3).
    Function.DEPARTMENT_HEAD: frozenset(
        {
            Permission.MESSAGING_USE,
            Permission.PARTNERS_USE,
            Permission.EXPENSES_READ,
            Permission.EXPENSES_SUBMIT,
            Permission.EXPENSES_VALIDATE,
            Permission.PAYOUT_OWN,
            Permission.COMMITMENTS_LIST,
            Permission.BUDGETS_READ,
        }
    ),
    Function.EMPLOYEE: frozenset(
        {
            Permission.MESSAGING_USE,
            Permission.PARTNERS_USE,
            Permission.EXPENSES_READ,
            Permission.EXPENSES_SUBMIT,
            Permission.PAYOUT_OWN,
            Permission.COMMITMENTS_LIST,
        }
    ),
    Function.GENERAL_MANAGER: frozenset(
        {
            Permission.MESSAGING_USE,
            Permission.PARTNERS_USE,
            Permission.PAYROLL_MASS_READ,
            Permission.EXPENSES_READ,
            Permission.EXPENSES_SUBMIT,
            Permission.PAYOUT_OWN,
            Permission.COMMITMENTS_LIST,
            # Circuits réglables (porteur, 18/11/2026) : la route est ouverte, `policies` ne
            # laisse valider que si le circuit en vigueur mobilise ce rôle.
            Permission.EXPENSES_VALIDATE,
        }
    ),
    Function.HR: frozenset(
        {
            Permission.MESSAGING_USE,
            Permission.PARTNERS_USE,
            Permission.EXPENSES_READ,
            Permission.EXPENSES_SUBMIT,
            Permission.PAYOUT_OWN,
            Permission.COMMITMENTS_LIST,
        }
    ),
    # Aucun accès métier (SPEC §3.2) : ce qui est technique, et ses propres conversations.
    Function.TECH_ADMIN: TECHNICAL_PERMISSIONS | {Permission.MESSAGING_USE},
    # Inscrire et confirmer la présidence (§5.4) ; tout voir (SPEC §3.2).
    Capacity.FOUNDER: frozenset(
        {
            Permission.MESSAGING_USE,
            Permission.PARTNERS_USE,
            Permission.FACTOR_RESETS_USE,
            Permission.DECISIONS_READ,
            Permission.DECISIONS_RECORD,
            Permission.CAPITAL_READ_OWN,
            Permission.CAPITAL_READ,
            Permission.CAPITAL_OPPOSE,
            Permission.CAPITAL_EXPORT,
            # Circuits réglables (porteur, 18/11/2026) : la route est ouverte, `policies` ne
            # laisse valider que si le circuit en vigueur mobilise les fondateurs (par défaut,
            # aucune place dans les circuits §5.2 et §5.3).
            Permission.CAPITAL_VALIDATE,
            Permission.EXPENSES_VALIDATE,
            # Tout voir (§3.2).
            Permission.EXPENSES_READ,
            Permission.EXPENSES_READ_ALL,
            Permission.COMMITMENTS_LIST,
            Permission.COMMITMENTS_READ_ALL,
            Permission.BUDGETS_READ,
            Permission.BUDGETS_READ_ALL,
            Permission.LOANS_READ,
            Permission.REVENUES_READ,
            Permission.SETTINGS_READ,
            Permission.MONTHLY_REPORT_READ,
            Permission.PAYROLL_MASS_READ,
        }
    ),
    # Ne voit pas le registre des décisions (ADR-0017, complément) ; la répartition du capital
    # et ses propres investissements seulement (SPEC §3.2).
    Capacity.EXTERNAL_SHAREHOLDER: frozenset(
        {
            Permission.MESSAGING_USE,
            Permission.CAPITAL_READ_OWN,
            Permission.EXPENSES_SUMMARY,
            Permission.MONTHLY_REPORT_READ,
        }
    ),
}


@dataclass(frozen=True)
class Roles:
    functions: frozenset[Function]
    capacities: frozenset[Capacity]
    # Droits des rôles réglés par décision (porteur, 18/11/2026) : par rôle, (ajoutés, retirés).
    rights: tuple[tuple[str, frozenset[str], frozenset[str]], ...] = ()


def role_rights(db: Session) -> tuple[tuple[str, frozenset[str], frozenset[str]], ...]:
    """Changements de droits en vigueur, nets par rôle (`policies.role_rights`)."""
    from jini.policies import role_rights as policy  # import tardif : la règle lit ce module

    def load() -> tuple[tuple[str, frozenset[str], frozenset[str]], ...]:
        changes = [
            policy.RightChange(r.role, r.permission, r.granted)
            for r in db.scalars(select(RoleRightChange).order_by(RoleRightChange.seq))
        ]
        return tuple((role, a, d) for role, (a, d) in sorted(policy.net(changes).items()))

    return reading.once(db, "role_rights", load)


def roles_of(db: Session, user_id: uuid.UUID, at: datetime) -> Roles:
    """Fonctions en cours et qualités actives à l'instant `at` (dates de début et de fin)."""
    return roles_of_many(db, [user_id], at)[user_id]


def roles_of_many(
    db: Session, user_ids: Collection[uuid.UUID], at: datetime
) -> dict[uuid.UUID, Roles]:
    """Les rôles de plusieurs personnes, sans une série de requêtes par personne.

    Une fonction ou qualité créée par l'initialisation ne compte qu'une fois l'initialisation
    confirmée par le Président et un fondateur (ADR-0022)."""
    asked = frozenset(user_ids)
    return dict(reading.once(db, ("roles", asked), lambda: _roles_of_many(db, asked, at), at))


def _roles_of_many(
    db: Session, user_ids: Collection[uuid.UUID], at: datetime
) -> dict[uuid.UUID, Roles]:
    functions = db.execute(
        select(
            FunctionAssignment.user_id,
            FunctionAssignment.function,
            FunctionAssignment.bootstrap_run_id,
        ).where(
            FunctionAssignment.user_id.in_(user_ids),
            FunctionAssignment.started_at <= at,
            or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > at),
        )
    ).all()
    capacities = db.execute(
        select(
            CapacityAssignment.user_id,
            CapacityAssignment.capacity,
            CapacityAssignment.bootstrap_run_id,
        ).where(
            CapacityAssignment.user_id.in_(user_ids),
            CapacityAssignment.started_at <= at,
            or_(CapacityAssignment.ended_at.is_(None), CapacityAssignment.ended_at > at),
        )
    ).all()
    runs = {run for _, _, run in [*functions, *capacities] if run is not None}
    confirmed = confirmed_runs(db, runs) if runs else frozenset()
    rights = role_rights(db)
    held: dict[uuid.UUID, tuple[set[Function], set[Capacity]]] = {
        uid: (set(), set()) for uid in user_ids
    }
    for uid, function, run in functions:
        if run is None or run in confirmed:
            held[uid][0].add(Function(function))
    for uid, capacity, run in capacities:
        if run is None or run in confirmed:
            held[uid][1].add(Capacity(capacity))
    # RG-02 (ADR-0030) : un associé extérieur n'ouvre de droits qu'avec au moins une action
    # effective. Un fondateur a ses droits dès le départ (décision du porteur, 17/11/2026).
    external = [uid for uid, (_, owned) in held.items() if Capacity.EXTERNAL_SHAREHOLDER in owned]
    for uid, shares in (effective_shares_of(db, external) if external else {}).items():
        if shares <= 0:
            held[uid][1].discard(Capacity.EXTERNAL_SHAREHOLDER)
    return {
        uid: Roles(functions=frozenset(f), capacities=frozenset(c), rights=rights)
        for uid, (f, c) in held.items()
    }


def permissions_for(roles: Roles) -> frozenset[Permission]:
    """Somme des permissions de base et de celles de chaque rôle (RG-01)."""
    from jini.policies import role_rights as policy  # import tardif : la règle lit ce module

    adjustments = {role: (added, removed) for role, added, removed in roles.rights}
    granted = set(BASE_PERMISSIONS)
    held: list[Function | Capacity] = [*roles.functions, *roles.capacities]
    for role in held:
        granted |= policy.apply(ROLE_PERMISSIONS.get(role, frozenset()), role.value, adjustments)
    return frozenset(granted)


def _sensitive(roles: Roles) -> bool:
    held: set[Function | Capacity] = {*roles.functions, *roles.capacities}
    return bool(held & SENSITIVE_ROLES)


def holds_sensitive_role(db: Session, user_id: uuid.UUID, at: datetime) -> bool:
    return _sensitive(roles_of(db, user_id, at))


# Comptes de test en local seulement (`Settings.passkeys_waived`), fixé au démarrage de l'API.
_waived = False


def waive_passkeys(settings: Settings) -> None:
    global _waived
    _waived = settings.passkeys_waived()
    if _waived:
        logger.warning("Comptes de test ou de démonstration : passkey non exigée")


def passkey_missing(roles: Roles, amr: tuple[str, ...]) -> bool:
    """Rôle sensible connecté sans passkey (D25)."""
    return not _waived and _sensitive(roles) and PASSKEY_AMR not in amr


def second_passkey_missing(roles: Roles, passkey_count: int | None) -> bool:
    """Rôle sensible avec moins de deux passkeys, ou un nombre inconnu (D19, ADR-0023)."""
    return (
        not _waived
        and _sensitive(roles)
        and (passkey_count is None or passkey_count < REQUIRED_PASSKEYS)
    )


def session_roles(db: Session, session: CurrentSession, at: datetime) -> Roles:
    """Rôles qui ouvrent un périmètre pour cette session : aucun (comme un employé sans rôle)
    tant qu'un rôle sensible n'a pas sa passkey (D25, ADR-0050, audit E1 du 22/12/2026).

    À utiliser pour tout calcul de « qui voit quoi » fondé sur les rôles derrière une permission
    de base (coffre-fort, objectifs, patrimoine) : `requires` ne protège que les autres."""
    roles = roles_of(db, session.user_id, at)
    if passkey_missing(roles, session.amr) or second_passkey_missing(roles, session.passkey_count):
        return Roles(frozenset(), frozenset(), roles.rights)
    return roles


def effective_permissions(
    roles: Roles, amr: tuple[str, ...], passkey_count: int | None
) -> frozenset[Permission]:
    """Permissions réellement ouvertes : celles de base seulement tant qu'une passkey manque, à
    la connexion (D25) ou à l'enregistrement (D19)."""
    if passkey_missing(roles, amr) or second_passkey_missing(roles, passkey_count):
        return BASE_PERMISSIONS
    return permissions_for(roles)


def recently_authenticated(session: CurrentSession, instant: datetime, settings: Settings) -> bool:
    """Authentification avec second facteur datant de moins de `reauthentication_minutes`.
    Comptes de test et démo Render (`_waived`) : le mot de passe seul suffit, mais récent."""
    if session.auth_time is None:
        return False
    if SECOND_FACTOR_AMR not in session.amr and not _waived:
        return False
    age = instant - session.auth_time
    return timedelta(0) <= age <= timedelta(minutes=settings.reauthentication_minutes)


def _refused(code: str, message: str) -> HTTPException:
    """403 avec un code stable, lu par l'interface pour proposer la bonne reconnexion."""
    return HTTPException(status_code=403, detail={"code": code, "message": message})


def _declare(dependency: Callable[..., Any], permission: str) -> Callable[..., Any]:
    setattr(dependency, PERMISSION_ATTRIBUTE, permission)
    return dependency


def _public() -> None:
    """Route ouverte à tous, déclarée comme telle."""


PUBLIC = Depends(_declare(_public, PUBLIC_PERMISSION))


def requires(permission: Permission, *, csrf: bool = False, recent_auth: bool = False) -> Any:
    """Dépendance : session valide (et jeton CSRF si `csrf`), passkey pour un rôle sensible,
    permission exigée, puis ré-authentification récente si `recent_auth` ; 403 sinon. Renvoie la
    session courante."""
    base = require_csrf if csrf else current_session

    def check(
        request: Request,
        session: Annotated[CurrentSession, Depends(base)],
        db: Annotated[Session, Depends(db_session, scope="function")],
    ) -> CurrentSession:
        instant = now(request)
        roles = roles_of(db, session.user_id, instant)
        if permission not in BASE_PERMISSIONS and passkey_missing(roles, session.amr):
            logger.warning("Accès refusé : rôle sensible connecté sans passkey")
            raise _refused("passkey_required", "Connectez-vous avec votre passkey.")
        if permission not in BASE_PERMISSIONS and second_passkey_missing(
            roles, session.passkey_count
        ):
            logger.warning("Accès refusé : rôle sensible avec moins de deux passkeys")
            raise _refused("second_passkey_required", "Enregistrez une seconde passkey.")
        if permission not in permissions_for(roles):
            raise HTTPException(status_code=403, detail=FORBIDDEN)
        if recent_auth and not recently_authenticated(session, instant, request.app.state.settings):
            logger.info("Action sensible : ré-authentification demandée")
            raise _refused("reauthentication_required", "Confirmez votre identité pour continuer.")
        return session

    return Depends(_declare(check, permission))
