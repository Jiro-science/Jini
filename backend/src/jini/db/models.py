"""Registre des modèles : importe chaque module pour qu'Alembic voie toutes les tables."""

from jini.audit.models import AuditEvent, AuditEventContext
from jini.db.base import Base
from jini.demo.models import DemoNote
from jini.identity.models import (
    CapacityAssignment,
    FunctionAssignment,
    LoginRequest,
    User,
    UserSession,
)

__all__ = [
    "AuditEvent",
    "AuditEventContext",
    "Base",
    "CapacityAssignment",
    "DemoNote",
    "FunctionAssignment",
    "LoginRequest",
    "User",
    "UserSession",
]
