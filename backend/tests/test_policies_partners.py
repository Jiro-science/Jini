"""Partenaires (§6.I, #167) : tableaux de cas de qui voit, crée et fait avancer une fiche."""

import uuid

import pytest

from jini.policies import partners as policy

OPS, SALES = uuid.uuid4(), uuid.uuid4()
PRES = policy.Member(roles=frozenset({"president"}))
GM = policy.Member(roles=frozenset({"general_manager"}))
FIN = policy.Member(roles=frozenset({"finance"}))
HEAD = policy.Member(roles=frozenset({"department_head"}), departments=frozenset({OPS}))
FOUNDER = policy.Member(roles=frozenset({"founder"}))
OPS_EMP = policy.Member(roles=frozenset({"employee"}), departments=frozenset({OPS}))
SALES_EMP = policy.Member(roles=frozenset({"employee"}), departments=frozenset({SALES}))
ASSOCIATE = policy.Member(roles=frozenset({"external_shareholder"}))


def _partner(status: str = "in_discussion", referent: policy.Member = PRES) -> policy.Partner:
    return policy.Partner(referent=referent.id, departments=frozenset({OPS}), status=status)


@pytest.mark.parametrize(
    ("case", "member", "seen"),
    [
        ("le Président voit tout", PRES, True),
        ("le directeur général aussi", GM, True),
        ("la finance aussi", FIN, True),
        ("un responsable de pôle aussi (la direction)", HEAD, True),
        ("un fondateur aussi", FOUNDER, True),
        ("un membre du pôle concerné", OPS_EMP, True),
        ("un membre d'un autre pôle, non", SALES_EMP, False),
        ("un associé extérieur, non", ASSOCIATE, False),
    ],
)
def test_who_sees_a_partner(case: str, member: policy.Member, seen: bool) -> None:
    assert policy.may_see(member, _partner()) is seen, case


def test_the_referent_always_sees_their_partner() -> None:
    assert policy.may_see(SALES_EMP, _partner(referent=SALES_EMP))


@pytest.mark.parametrize(
    ("case", "member", "referent", "allowed"),
    [
        ("le Président, référent lui-même", PRES, PRES, True),
        ("la finance, un employé du pôle pour référent", FIN, OPS_EMP, True),
        ("un responsable de pôle", HEAD, HEAD, True),
        ("un référent hors du pôle concerné : refusé", PRES, SALES_EMP, False),
        ("un employé ne crée pas", OPS_EMP, OPS_EMP, False),
        ("un fondateur ne crée pas (il suit)", FOUNDER, FOUNDER, False),
    ],
)
def test_who_creates_a_partner(
    case: str, member: policy.Member, referent: policy.Member, allowed: bool
) -> None:
    decision = policy.may_create(member, referent, frozenset({OPS}))
    assert decision.allowed is allowed, case


@pytest.mark.parametrize(
    ("current", "target", "allowed"),
    [
        ("targeted", "in_discussion", True),
        ("targeted", "to_sign", False),
        ("targeted", "ended", True),
        ("in_discussion", "to_sign", True),
        ("in_discussion", "targeted", False),
        ("to_sign", "in_discussion", True),
        ("to_sign", "signed", False),  # seulement par la signature
        ("in_discussion", "signed", False),
        ("signed", "ended", True),
        ("signed", "in_discussion", False),
        ("ended", "in_discussion", True),  # choix prudent, avec un pourquoi
        ("ended", "to_sign", False),
        ("in_discussion", "unknown", False),
    ],
)
def test_status_moves_by_the_referent(current: str, target: str, allowed: bool) -> None:
    assert policy.may_move(PRES, _partner(current), target).allowed is allowed


@pytest.mark.parametrize(
    ("case", "member"),
    [("la finance suit et commente", FIN), ("un membre du pôle aussi", OPS_EMP)],
)
def test_only_the_referent_moves_the_status(case: str, member: policy.Member) -> None:
    assert not policy.may_move(member, _partner(), "to_sign").allowed, case
    assert policy.next_statuses(member, _partner()) == [], case


@pytest.mark.parametrize(
    ("status", "member", "allowed"),
    [
        ("in_discussion", PRES, True),
        ("to_sign", PRES, True),
        ("targeted", PRES, False),
        ("signed", PRES, False),
        ("ended", PRES, False),
        ("to_sign", FIN, False),  # pas le référent
        ("to_sign", SALES_EMP, False),  # ne voit pas la fiche
    ],
)
def test_who_sends_a_partner_to_signature(
    status: str, member: policy.Member, allowed: bool
) -> None:
    assert policy.may_send_for_signature(member, _partner(status)).allowed is allowed
