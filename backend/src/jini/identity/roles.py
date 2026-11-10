"""Qualités et fonctions (SPEC §3.1, GLOSSARY.md) : identifiants partagés par les modèles, le
calcul des droits et le module `policies`."""

from enum import StrEnum


class Function(StrEnum):
    PRESIDENT = "president"
    GENERAL_MANAGER = "general_manager"
    FINANCE = "finance"
    DEPARTMENT_HEAD = "department_head"
    EMPLOYEE = "employee"
    TECH_ADMIN = "tech_admin"
    HR = "hr"


class Capacity(StrEnum):
    FOUNDER = "founder"
    EXTERNAL_SHAREHOLDER = "external_shareholder"


# Rôles sensibles : passkey exigée à chaque connexion (D25, SPEC §10.3).
SENSITIVE_ROLES: frozenset[Function | Capacity] = frozenset(
    {Capacity.FOUNDER, Function.PRESIDENT, Function.FINANCE, Function.TECH_ADMIN}
)
