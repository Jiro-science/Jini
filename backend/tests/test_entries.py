"""Toute saisie, sur toutes les routes : une date passe par `EntryDate` (une année invraisemblable
est refusée), et un texte obligatoire ne se remplit pas avec des espaces."""

import types
from datetime import UTC, date, datetime
from typing import Annotated, Any, Union, get_args, get_origin

import pytest
from annotated_types import MinLen
from pydantic import BaseModel, TypeAdapter, ValidationError

from jini.config import Settings
from jini.dates import AcquiredDate, EntryDate, local_day
from jini.http.route_check import iter_api_routes
from jini.main import create_app


def _bare_date(annotation: Any) -> bool:
    """Vrai si le type contient une `date` sans borne."""
    if annotation is date:
        return True
    if get_origin(annotation) is Annotated:
        return False
    if get_origin(annotation) in (Union, types.UnionType, list):
        return any(_bare_date(a) for a in get_args(annotation))
    return False


def _bodies() -> set[type[BaseModel]]:
    found: set[type[BaseModel]] = set()
    for item in iter_api_routes(create_app(Settings())):
        field = item.route.body_field
        model = field.field_info.annotation if field is not None else None
        if isinstance(model, type) and issubclass(model, BaseModel):
            found.add(model)
    return found


def test_the_day_is_the_one_of_libreville() -> None:
    # Entre minuit et 1 h à Libreville, l'UTC est encore la veille : la date du jour est permise.
    assert local_day(datetime(2026, 12, 31, 22, 59, tzinfo=UTC)) == date(2026, 12, 31)
    assert local_day(datetime(2026, 12, 31, 23, 0, tzinfo=UTC)) == date(2027, 1, 1)


def test_an_asset_is_never_older_than_the_company() -> None:
    acquired: TypeAdapter[date] = TypeAdapter(AcquiredDate)
    assert acquired.validate_python("2025-01-01") == date(2025, 1, 1)
    for value in ("2024-12-31", "1987-05-04", "0206-05-04"):
        with pytest.raises(ValidationError):
            acquired.validate_python(value)


def test_every_entered_date_is_bounded() -> None:
    bodies = _bodies()
    assert len(bodies) > 20
    loose = [
        f"{model.__name__}.{name}"
        for model in bodies
        for name, field in model.model_fields.items()
        if _bare_date(field.annotation) and not field.metadata
    ]
    assert loose == []


@pytest.mark.parametrize("value", ["1900-01-01", "0206-05-01", "1999-12-31"])
def test_an_absurd_year_is_refused(value: str) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(EntryDate).validate_python(value)


def test_an_ordinary_date_is_kept() -> None:
    assert TypeAdapter(EntryDate).validate_python("2000-01-01") == date(2000, 1, 1)


# Un mot de passe se garde tel quel ; un message d'espaces est refusé par la route (message_empty).
AS_TYPED = {"ExportIn.password"}


def _refuses_blank(model: type[BaseModel], name: str) -> bool:
    try:
        model.__pydantic_validator__.validate_assignment(model.model_construct(), name, " " * 12)
    except ValidationError:
        return True
    return False


def test_a_required_text_is_never_blank() -> None:
    checked = 0
    blank = []
    for model in _bodies():
        if model.__module__.startswith("jini.messaging"):
            continue
        for name, field in model.model_fields.items():
            label = f"{model.__name__}.{name}"
            required = any(isinstance(m, MinLen) for m in field.metadata)
            if "str" not in str(field.annotation) or not required or label in AS_TYPED:
                continue
            checked += 1
            if not _refuses_blank(model, name):
                blank.append(label)
    assert checked > 15
    assert blank == []
