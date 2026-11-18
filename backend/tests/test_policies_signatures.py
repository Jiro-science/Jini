"""Signature électronique (§6.H) : tableaux de cas de policies.signatures."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from jini.policies.signatures import (
    Request,
    RequestStatus,
    Signer,
    SignerStatus,
    consent,
    may_act,
    may_cancel,
    otp_usable,
    signer_status,
    status,
    valid_setup,
)

NOW = datetime(2026, 11, 18, 12, tzinfo=UTC)
LATER = NOW + timedelta(days=10)
A, B, SENDER = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def request(*signers: Signer, sequential: bool = True, cancelled: bool = False) -> Request:
    return Request(sequential, signers, LATER, NOW if cancelled else None)


def test_sequential_order() -> None:
    r = request(Signer(A, 1), Signer(B, 2))
    assert signer_status(r, r.signers[0], NOW) is SignerStatus.TO_SIGN
    assert signer_status(r, r.signers[1], NOW) is SignerStatus.WAITING
    assert not may_act(r, B, NOW).allowed  # pas encore son tour
    after = request(Signer(A, 1, signed_at=NOW), Signer(B, 2))
    assert may_act(after, B, NOW).allowed
    parallel = request(Signer(A, 1), Signer(B, 2), sequential=False)
    assert may_act(parallel, B, NOW).allowed


@pytest.mark.parametrize(
    ("case", "req", "at", "expected"),
    [
        ("en cours", request(Signer(A, 1)), NOW, RequestStatus.IN_PROGRESS),
        ("terminée", request(Signer(A, 1, signed_at=NOW)), NOW, RequestStatus.COMPLETED),
        (
            "refusée",
            request(Signer(A, 1, declined_at=NOW), Signer(B, 2)),
            NOW,
            RequestStatus.DECLINED,
        ),
        ("annulée", request(Signer(A, 1), cancelled=True), NOW, RequestStatus.CANCELLED),
        ("expirée", request(Signer(A, 1)), LATER, RequestStatus.EXPIRED),
        # Signée juste avant l'échéance : terminée, même lue après.
        (
            "terminée avant l'échéance",
            request(Signer(A, 1, signed_at=NOW)),
            LATER,
            RequestStatus.COMPLETED,
        ),
    ],
)
def test_request_status(case: str, req: Request, at: datetime, expected: RequestStatus) -> None:
    assert status(req, at) is expected, case


def test_who_may_act() -> None:
    r = request(Signer(A, 1))
    assert not may_act(r, B, NOW).allowed  # pas signataire
    assert not may_act(request(Signer(A, 1, signed_at=NOW)), A, NOW).allowed  # déjà signé
    assert not may_act(r, A, LATER).allowed  # expirée
    assert not may_act(request(Signer(A, 1), cancelled=True), A, NOW).allowed


def test_only_the_sender_cancels_a_running_request() -> None:
    r = request(Signer(A, 1))
    assert may_cancel(r, SENDER, SENDER, NOW).allowed
    assert not may_cancel(r, SENDER, A, NOW).allowed
    assert not may_cancel(request(Signer(A, 1, signed_at=NOW)), SENDER, SENDER, NOW).allowed


@pytest.mark.parametrize(
    ("case", "signers", "expires", "ok"),
    [
        ("un compte", [(A, None)], LATER, True),
        ("une adresse", [(None, "ext@example.org")], LATER, True),
        ("aucun", [], LATER, False),
        ("deux fois le même", [(A, None), (A, None)], LATER, False),
        (
            "même adresse, casse différente",
            [(None, "x@example.org"), (None, "X@example.org")],
            LATER,
            False,
        ),
        ("ni compte ni adresse", [(None, " ")], LATER, False),
        ("échéance trop proche", [(A, None)], NOW + timedelta(hours=2), False),
        ("échéance trop lointaine", [(A, None)], NOW + timedelta(days=91), False),
    ],
)
def test_valid_setup(case: str, signers: list, expires: datetime, ok: bool) -> None:  # type: ignore[type-arg]
    assert (valid_setup(signers, SENDER, NOW, expires) is None) is ok, case


@pytest.mark.parametrize(
    ("attempts", "used", "age", "usable"),
    [
        (0, False, timedelta(minutes=1), True),
        (5, False, timedelta(minutes=1), False),  # trop d'essais
        (0, True, timedelta(minutes=1), False),  # déjà servi
        (0, False, timedelta(minutes=11), False),  # expiré
    ],
)
def test_one_time_codes(attempts: int, used: bool, age: timedelta, usable: bool) -> None:
    assert otp_usable(NOW - age, attempts, used, NOW) is usable


def test_the_consent_names_the_exact_document() -> None:
    assert "abc123" in consent("abc123")
