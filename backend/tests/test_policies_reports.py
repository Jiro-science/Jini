"""Signalements sur le capital (SPEC §4.4, §5.6) : tableaux de cas (D24)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from jini.policies.reports import (
    ReportStatus,
    choose_handler,
    followup_stage,
    may_change,
    may_report,
    may_report_now,
)

OWNER, FOUND_A, FOUND_B, OTHER = sorted((uuid.uuid4() for _ in range(4)), key=str)
S = ReportStatus


@pytest.mark.parametrize(("actor", "allowed"), [(OWNER, True), (FOUND_A, True), (OTHER, False)])
def test_may_report(actor: uuid.UUID, allowed: bool) -> None:
    assert may_report(actor, {OWNER}, {FOUND_A, FOUND_B}).allowed is allowed


@pytest.mark.parametrize(
    ("concerned", "counts", "expected"),
    [
        (set(), {}, min(FOUND_A, FOUND_B, key=str)),
        ({FOUND_A}, {}, FOUND_B),  # le fondateur concerné est exclu
        (set(), {FOUND_A: 2, FOUND_B: 0}, FOUND_B),  # à tour de rôle : le moins chargé
        ({FOUND_A, FOUND_B}, {}, None),  # personne : registre des décisions
    ],
)
def test_choose_handler(
    concerned: set[uuid.UUID], counts: dict[uuid.UUID, int], expected: uuid.UUID | None
) -> None:
    assert choose_handler({FOUND_A, FOUND_B}, concerned, counts) == expected


@pytest.mark.parametrize(
    ("actor", "handler", "current", "target", "allowed"),
    [
        (FOUND_A, FOUND_A, S.OPEN, S.UNDER_REVIEW, True),
        (FOUND_A, FOUND_A, S.UNDER_REVIEW, S.RESOLVED, True),
        (FOUND_A, FOUND_A, S.OPEN, S.REJECTED, True),
        (FOUND_B, FOUND_A, S.OPEN, S.UNDER_REVIEW, False),  # pas le fondateur désigné
        (FOUND_A, None, S.OPEN, S.UNDER_REVIEW, False),
        (FOUND_A, FOUND_A, S.RESOLVED, S.REJECTED, False),  # clos : définitif
        (FOUND_A, FOUND_A, S.UNDER_REVIEW, S.OPEN, False),
    ],
)
def test_may_change(
    actor: uuid.UUID,
    handler: uuid.UUID | None,
    current: ReportStatus,
    target: ReportStatus,
    allowed: bool,
) -> None:
    assert may_change(actor, handler, current, target).allowed is allowed


T0 = datetime(2026, 11, 1, 9, tzinfo=UTC)
DAY = timedelta(days=1)


@pytest.mark.parametrize(
    ("effective_at", "now", "allowed"),
    [
        (None, T0, True),  # pas encore effective : on peut signaler
        (T0, T0 + 30 * DAY, True),  # dernier jour
        (T0, T0 + 30 * DAY + timedelta(seconds=1), False),  # délai écoulé
    ],
)
def test_report_window(effective_at: datetime | None, now: datetime, allowed: bool) -> None:
    assert may_report_now(effective_at, now, 30 * DAY).allowed is allowed


@pytest.mark.parametrize(
    ("answered", "days", "expected"),
    [
        (False, 6, None),
        (False, 7, "reminder"),
        (False, 13, "reminder"),
        (False, 14, "escalation"),
        (True, 20, None),  # une réponse arrête tout
    ],
)
def test_followup_stage(answered: bool, days: int, expected: str | None) -> None:
    assert followup_stage(T0, answered, T0 + days * DAY, 7 * DAY, 14 * DAY) == expected
