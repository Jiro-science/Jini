"""Droits des rôles en données (porteur, 18/11/2026 : « des trucs scalables qui peuvent
supporter l'évolution » ; un rôle comme le directeur général n'est pas encore formalisé).

Les droits de chaque rôle partent de `ROLE_PERMISSIONS` (le code, conforme à la SPEC) ; une
**décision du registre**, toujours **confirmée par un fondateur** (jamais par le Président seul,
`policies.decisions`), accorde ou retire un droit à un rôle. Le dernier changement d'un couple
(rôle, droit) fait foi.

Garde-fous fixes (ne se règlent pas) :
- l'administrateur technique n'a jamais de droit métier (SPEC §3.2) ;
- les droits de base de toute session ne se retirent pas ;
- le Président et les fondateurs gardent le droit de lire et d'inscrire les décisions : sinon,
  plus personne ne pourrait corriger un mauvais réglage ;
- les moyens de remboursement (RIB, mobile money) restent à la finance seule : « les infos
  personnelles doivent le rester » (porteur, 18/11/2026) ;
- les salaires et fiches de paie restent au Président et à la finance (SPEC §3.3, RG-25) ;
- les droits techniques nouveaux restent à l'administrateur technique (ADR-0062) ;
- l'authentification forte (passkey des rôles sensibles) s'applique toujours, en plus.
Interface pure ; tests/test_policies_role_rights.py en est la spécification (D24).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from jini.identity.permissions import BASE_PERMISSIONS, TECHNICAL_PERMISSIONS, Permission
from jini.identity.roles import Capacity, Function
from jini.policies.common import PolicyDecision, allow, block

ROLES: tuple[str, ...] = (
    *(f.value for f in Function if f is not Function.TECH_ADMIN),
    *(c.value for c in Capacity),
)
# Le circuit des décisions doit toujours pouvoir corriger un réglage.
PROTECTED: frozenset[tuple[str, Permission]] = frozenset(
    {
        (Function.PRESIDENT.value, Permission.DECISIONS_READ),
        (Function.PRESIDENT.value, Permission.DECISIONS_RECORD),
        (Capacity.FOUNDER.value, Permission.DECISIONS_READ),
        (Capacity.FOUNDER.value, Permission.DECISIONS_RECORD),
    }
)
# Données personnelles : jamais accordées au-delà de ces rôles.
PERSONAL_DATA: dict[Permission, frozenset[str]] = {
    Permission.PAYOUT_READ: frozenset({Function.FINANCE.value}),
    # Salaires et fiches de paie : le Président et la finance seuls (SPEC §3.3, RG-16, RG-25).
    Permission.PAYROLL_MANAGE: frozenset({Function.FINANCE.value, Function.PRESIDENT.value}),
    # Masse salariale, détaillée par pôle : jamais au-delà des rôles choisis par le porteur
    # (22/12/2026) : la direction (Président, directeur général), la finance et les fondateurs.
    Permission.PAYROLL_MASS_READ: frozenset(
        {
            Function.FINANCE.value,
            Function.PRESIDENT.value,
            Function.GENERAL_MANAGER.value,
            Capacity.FOUNDER.value,
        }
    ),
}
PERSONAL_REFUSALS: dict[Permission, str] = {
    Permission.PAYOUT_READ: "Les moyens de remboursement restent à la finance seule",
    Permission.PAYROLL_MANAGE: "Les salaires restent au Président et à la finance",
    Permission.PAYROLL_MASS_READ: (
        "La masse salariale reste à la direction, à la finance et aux fondateurs"
    ),
}
# Inscrire un employé reste accordable par décision, comme avant l'ADR-0062.
GRANTABLE: tuple[Permission, ...] = tuple(
    p
    for p in Permission
    if p not in BASE_PERMISSIONS | (TECHNICAL_PERMISSIONS - {Permission.EMPLOYEES_REGISTER})
)


@dataclass(frozen=True)
class RightChange:
    role: str
    permission: str
    granted: bool


def may_change(change: RightChange) -> PolicyDecision:
    if change.role == Function.TECH_ADMIN.value:
        return block("L'administrateur technique n'a jamais de droit métier")
    if change.role not in ROLES:
        return block("Rôle inconnu")
    if change.permission not in {p.value for p in GRANTABLE}:
        return block("Droit inconnu ou droit de base (toujours présent)")
    permission = Permission(change.permission)
    if change.granted and change.role not in PERSONAL_DATA.get(permission, frozenset(ROLES)):
        return block(PERSONAL_REFUSALS[permission])
    if not change.granted and (change.role, permission) in PROTECTED:
        return block("Le Président et les fondateurs gardent l'accès au registre des décisions")
    return allow()


def net(changes: Iterable[RightChange]) -> dict[str, tuple[frozenset[str], frozenset[str]]]:
    """Changements dans l'ordre → par rôle, (droits ajoutés, droits retirés) ; le dernier fait
    foi pour chaque couple."""
    last: dict[tuple[str, str], bool] = {}
    for change in changes:
        if may_change(change).allowed:  # un changement invalide ne s'applique jamais
            last[(change.role, change.permission)] = change.granted
    result: dict[str, tuple[set[str], set[str]]] = {}
    for (role, permission), granted in last.items():
        added, removed = result.setdefault(role, (set(), set()))
        (added if granted else removed).add(permission)
    return {r: (frozenset(a), frozenset(d)) for r, (a, d) in result.items()}


def apply(
    defaults: frozenset[Permission],
    role: str,
    adjustments: Mapping[str, tuple[frozenset[str], frozenset[str]]],
) -> frozenset[Permission]:
    """Droits d'un rôle : ceux du code, plus les ajouts, moins les retraits."""
    if role == Function.TECH_ADMIN.value or role not in adjustments:
        return defaults
    added, removed = adjustments[role]
    result = (set(defaults) | {Permission(p) for p in added}) - {Permission(p) for p in removed}
    return frozenset(result)
