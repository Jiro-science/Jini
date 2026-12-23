"""Guide filtré par permission (SPEC §4.9, #23) : tableaux de cas, sans base."""

import pytest

from jini.guide import content
from jini.identity.permissions import BASE_PERMISSIONS, ROLE_PERMISSIONS, Permission
from jini.identity.roles import Capacity, Function


def _permissions(*roles: Function | Capacity) -> set[str]:
    granted = {str(p) for p in BASE_PERMISSIONS}
    for role in roles:
        granted |= {str(p) for p in ROLE_PERMISSIONS.get(role, frozenset())}
    return granted


def _ids(sections: list[content.Section]) -> list[str]:
    return [s.id for s in sections]


def test_every_section_has_a_known_permission_and_a_unique_id() -> None:
    ids = [s.id for s in content.GUIDE]
    assert len(ids) == len(set(ids))
    assert all(isinstance(s.permission, Permission) for s in content.GUIDE)
    assert all(s.body and s.path.startswith("/") for s in content.GUIDE)
    assert {s.theme for s in content.GUIDE} == {theme for theme, _ in content.THEMES}
    assert all(s.summary for s in content.GUIDE)
    assert set(content.TOUR_ORDER) <= set(ids)
    assert all(content.GUIDE[ids.index(k)].tour for k in content.TOUR_ORDER)


@pytest.mark.parametrize(
    ("roles", "shown", "hidden"),
    [
        ((Function.EMPLOYEE,), {"a-faire", "depenses", "patrimoine"}, {"capital-registre"}),
        ((Capacity.EXTERNAL_SHAREHOLDER,), {"capital"}, {"depenses-payer", "reglages"}),
        ((Function.FINANCE,), {"depenses-payer", "capital-valider"}, {"export"}),
        ((Capacity.FOUNDER,), {"capital-opposition", "export"}, {"depenses-payer"}),
        ((), {"a-faire", "compte", "annuaire"}, {"capital", "depenses"}),
    ],
)
def test_sections_follow_permissions(
    roles: tuple[Function | Capacity, ...], shown: set[str], hidden: set[str]
) -> None:
    ids = set(_ids(content.sections_for(_permissions(*roles))))
    assert shown <= ids
    assert not hidden & ids


def test_cumulated_roles_show_each_section_once() -> None:
    both = content.sections_for(_permissions(Function.PRESIDENT, Capacity.FOUNDER))
    ids = _ids(both)
    assert len(ids) == len(set(ids))
    alone = set(_ids(content.sections_for(_permissions(Function.PRESIDENT))))
    assert alone <= set(ids)


@pytest.mark.parametrize(
    ("roles", "first_steps"),
    [
        ((Function.EMPLOYEE,), ["a-faire", "depenses", "patrimoine", "objectifs"]),
        ((Function.FINANCE,), ["a-faire", "capital-valider", "depenses-payer"]),
        ((), ["a-faire", "patrimoine", "objectifs", "compte"]),
    ],
)
def test_the_tour_adapts_to_the_role(
    roles: tuple[Function | Capacity, ...], first_steps: list[str]
) -> None:
    tour = _ids(content.tour_for(_permissions(*roles)))
    assert len(tour) == content.TOUR_LENGTH
    assert tour[: len(first_steps)] == first_steps


def test_the_notice_covers_d47() -> None:
    text = " ".join(t + " " + x for t, x in content.NOTICE)
    for word in ("OVHcloud", "Cloudflare", "États-Unis", "Netim", "Scaleway", "10 ans", "12 mois"):
        assert word in text
    assert content.NOTICE_PROVISIONAL


def test_the_short_notice_keeps_every_title_and_stays_short() -> None:
    assert [t for t, _ in content.NOTICE_SUMMARY] == [t for t, _ in content.NOTICE]
    assert sum(len(x) for _, x in content.NOTICE_SUMMARY) < 700
    assert "privacy@example.org" in content.notice_summary("privacy@example.org")[-1][1]
