"""La base est validée avant la réponse : personne ne lit « enregistré » trop tôt."""

from pathlib import Path
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session

import jini
from jini.config import Settings
from jini.db.session import db_session


def test_a_failed_commit_is_never_announced_as_a_success(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_self: Session) -> None:
        raise RuntimeError("enregistrement refusé")

    monkeypatch.setattr(Session, "commit", broken)
    app = FastAPI()
    app.state.settings = Settings(db_app_password=SecretStr("x"))

    @app.post("/write")
    def write(_db: Annotated[Session, Depends(db_session, scope="function")]) -> dict[str, bool]:
        return {"saved": True}

    response = TestClient(app, raise_server_exceptions=False).post("/write")
    assert response.status_code == 500


def test_every_route_commits_before_answering() -> None:
    root = Path(jini.__file__).parent
    late = [p.name for p in root.rglob("*.py") if "Depends(db_session)" in p.read_text("utf-8")]
    assert late == []
