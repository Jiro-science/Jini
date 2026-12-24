"""Réglages courants : routes (SPEC §7.2, RG-18).

- `GET /api/settings` : chaque réglage, sa valeur en vigueur et son origine (configuration ou
  Jini), et l'historique ; pour le Président, la finance et les fondateurs.
- `POST /api/settings` : le Président change un réglage, avec un pourquoi ; action sensible
  (authentification récente), auditée et ancrée immédiatement. Effet immédiat, sans circuit
  (§5.5 : seuls les paramètres statutaires suivent le circuit).
- `GET` et `POST /api/settings/technical` : la même chose pour l'administrateur technique, limitée
  aux réglages `TECHNICAL` (ADR-0062) ; le Président et les fondateurs sont prévenus.

Menace : l'administrateur technique lit ou change un réglage du métier. La liste est fermée, dans
`policies.settings`, et l'historique qu'il voit s'y limite aussi.
"""

import hashlib
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.company_settings.models import SettingChange
from jini.company_settings.service import overrides
from jini.config import Settings
from jini.db.session import db_session
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.integrity.anchoring import request_anchor
from jini.mail import JiniPath, NotificationTitle
from jini.organisation.models import PersonProfile
from jini.people.signup_routes import overseers
from jini.policies.settings import (
    BY_KEY,
    CATALOG,
    TECHNICAL,
    SettingKind,
    consistent,
    normalize,
    typed,
)

router = APIRouter(tags=["settings"])
DB = Annotated[Session, Depends(db_session, scope="function")]


class SettingOut(BaseModel):
    key: str
    kind: str
    minimum: int
    maximum: int
    choices: list[str]
    value: str | None
    # « jini » si saisi dans Jini, « config » si la valeur vient de la configuration.
    source: str
    # Valeur de la configuration : celle à laquelle on peut revenir.
    origin: str | None


class ChangeOut(BaseModel):
    key: str
    value: str
    rationale: str
    changed_by: str
    changed_at: datetime


class SettingsView(BaseModel):
    settings: list[SettingOut]
    history: list[ChangeOut]


def _plain(value: object) -> str | None:
    if isinstance(value, bool):
        return "1" if value else "0"
    return None if value is None else str(value)


@router.get("/settings", response_model=SettingsView)
def settings_view(
    request: Request,
    _session: Annotated[CurrentSession, requires(Permission.SETTINGS_READ)],
    db: DB,
) -> SettingsView:
    return _view(request, db, frozenset(BY_KEY))


@router.get("/settings/technical", response_model=SettingsView)
def technical_view(
    request: Request,
    _session: Annotated[CurrentSession, requires(Permission.SETTINGS_TECHNICAL)],
    db: DB,
) -> SettingsView:
    return _view(request, db, TECHNICAL)


def _view(request: Request, db: Session, keys: frozenset[str]) -> SettingsView:
    config: Settings = request.app.state.settings
    saved = overrides(db)
    rows = db.scalars(
        select(SettingChange)
        .where(SettingChange.key.in_(keys))
        .order_by(SettingChange.seq.desc())
        .limit(200)
    ).all()
    names = {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
        )
    }
    return SettingsView(
        settings=[
            SettingOut(
                key=s.key,
                kind=s.kind.value,
                minimum=s.minimum,
                maximum=s.maximum,
                choices=list(s.choices),
                value=_plain(saved.get(s.key, getattr(config, s.key))),
                source="jini" if s.key in saved else "config",
                origin=_plain(getattr(config, s.key)),
            )
            for s in CATALOG
            if s.key in keys
        ],
        history=[
            ChangeOut(
                key=r.key,
                value=r.value,
                rationale=r.rationale,
                changed_by=names.get(r.changed_by, ""),
                changed_at=r.changed_at,
            )
            for r in rows
        ],
    )


class SettingIn(BaseModel):
    key: str = Field(max_length=64)
    value: str = Field(max_length=120)
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _why(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("pourquoi trop court")
        return value


class SettingSaved(BaseModel):
    key: str
    value: str


def _trace(key: str, value: str) -> dict[str, str]:
    """Ce que le journal retient de la valeur : jamais de texte libre. Un texte y laisse son
    empreinte, qui prouve la valeur de la ligne du réglage ; une adresse mail, rien."""
    kind = next(s.kind for s in CATALOG if s.key == key)
    if kind is SettingKind.TEXT:
        return {"value_sha256": hashlib.sha256(value.encode()).hexdigest()}
    return {} if kind is SettingKind.EMAIL else {"value": value}


@router.post("/settings", response_model=SettingSaved)
def change_setting(
    request: Request,
    body: SettingIn,
    session: Annotated[
        CurrentSession, requires(Permission.SETTINGS_MANAGE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> SettingSaved:
    return _change(request, body, session, db)


@router.post("/settings/technical", response_model=SettingSaved)
def change_technical(
    request: Request,
    body: SettingIn,
    session: Annotated[
        CurrentSession, requires(Permission.SETTINGS_TECHNICAL, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> SettingSaved:
    if body.key not in TECHNICAL:
        raise HTTPException(
            status_code=403,
            detail={"code": "setting_not_technical", "message": "Ce réglage est au Président."},
        )
    saved = _change(request, body, session, db)
    db.commit()
    notify(
        db,
        request.app.state.mail_sender,
        overseers(db, now(request)),
        NotificationTitle.TECHNICAL_SETTING_CHANGED,
        path=JiniPath("/reglages"),
    )
    return saved


def _change(
    request: Request, body: SettingIn, session: CurrentSession, db: Session
) -> SettingSaved:
    value = normalize(body.key, body.value)
    if value is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "setting_value_invalid", "message": "Valeur hors des bornes."},
        )
    # Un changement à la fois : la règle croisée se vérifie sur l'état le plus récent.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jini.settings', 0))"))
    config: Settings = request.app.state.settings
    values = {s.key: getattr(config, s.key) for s in CATALOG}
    values.update(overrides(db))
    values[body.key] = typed(body.key, value)
    problem = consistent(values)
    if problem:
        raise HTTPException(
            status_code=422, detail={"code": "setting_inconsistent", "message": problem}
        )
    instant = now(request)
    row = SettingChange(
        key=body.key,
        value=value,
        rationale=body.rationale,
        changed_by=session.user_id,
        changed_at=instant,
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="setting.changed",
        actor_id=session.user_id,
        resource_type="setting",
        resource_id=row.id,
        occurred_at=instant,
        after={"key": body.key} | _trace(body.key, value),
        rationale=body.rationale,
        context=Context(
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        ),
    )
    request_anchor(db, "setting.changed", instant)
    if body.key == "capital_lift_objection_days":
        # Le Président lève les oppositions et règle ce délai : les fondateurs doivent le savoir.
        db.commit()
        notify(
            db,
            request.app.state.mail_sender,
            holders(db, instant).founders,
            NotificationTitle.LIFT_OBJECTION_CHANGED,
            path=JiniPath("/reglages"),
        )
    return SettingSaved(key=body.key, value=value)
