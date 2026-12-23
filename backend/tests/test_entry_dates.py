"""Toute date saisie passe par `EntryDate` : une année invraisemblable est refusée."""

import types
from datetime import date
from typing import Annotated, Any, Union, get_args, get_origin

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from jini.config import Settings
from jini.dates import EntryDate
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
