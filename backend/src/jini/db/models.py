"""Registre des modèles : importe chaque module pour qu'Alembic voie toutes les tables."""

from jini.db.base import Base
from jini.demo.models import DemoNote
from jini.identity.models import LoginRequest, User, UserSession

__all__ = ["Base", "DemoNote", "LoginRequest", "User", "UserSession"]
