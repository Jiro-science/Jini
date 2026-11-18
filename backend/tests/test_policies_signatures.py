"""Signature électronique (§6.H) : tableaux de cas de policies.signatures."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from jini.policies.signatures import (
    Field,
    Request,
    RequestStatus,
    Signer,
    SignerStatus,
    check_values,
    consent,
    may_act,
    may_cancel,
    otp_usable,
    signer_status,
    status,
    valid_field,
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


FIELD_MENTION = uuid.uuid4()
FIELD_DATE = uuid.uuid4()
FIELD_BOX = uuid.uuid4()
FIELDS = [
    Field(FIELD_MENTION, "Mention", "mention", True, "Lu et approuvé"),
    Field(FIELD_DATE, "Date", "date"),
    Field(FIELD_BOX, "J'accepte les conditions", "checkbox"),
]


@pytest.mark.parametrize(
    ("case", "values", "ok"),
    [
        (
            "tout est rempli",
            {
                str(FIELD_MENTION): "Lu et  approuvé",
                str(FIELD_DATE): "2026-11-18",
                str(FIELD_BOX): "oui",
            },
            True,
        ),
        (
            "mention différente",
            {str(FIELD_MENTION): "Lu", str(FIELD_DATE): "2026-11-18", str(FIELD_BOX): "oui"},
            False,
        ),
        (
            "date invalide",
            {
                str(FIELD_MENTION): "Lu et approuvé",
                str(FIELD_DATE): "18/11/2026",
                str(FIELD_BOX): "oui",
            },
            False,
        ),
        (
            "case obligatoire non cochée",
            {
                str(FIELD_MENTION): "Lu et approuvé",
                str(FIELD_DATE): "2026-11-18",
                str(FIELD_BOX): "non",
            },
            False,
        ),
        ("champ obligatoire vide", {str(FIELD_DATE): "2026-11-18", str(FIELD_BOX): "oui"}, False),
        ("champ inconnu", {str(uuid.uuid4()): "x"}, False),
    ],
)
def test_filled_values(case: str, values: dict[str, str], ok: bool) -> None:
    _, problem = check_values(FIELDS, values)
    assert (problem is None) is ok, case


@pytest.mark.parametrize(
    ("label", "kind", "expected", "ok"),
    [
        ("Ville", "text", None, True),
        ("Mention", "mention", None, False),  # texte exact manquant
        ("X", "text", None, False),
        ("Signature dessinée", "drawing", None, False),
    ],
)
def test_field_definition(label: str, kind: str, expected: str | None, ok: bool) -> None:
    assert (valid_field(label, kind, expected) is None) is ok


@pytest.mark.parametrize(
    ("strokes", "ok"),
    [
        ([[[0.1, 0.2], [0.3, 0.4]]], True),
        ([], False),
        ([[]], False),
        ([[[1.5, 0.2]]], False),
        ([[[0.1, 0.1]] * 3001], False),
    ],
)
def test_drawing_is_bounded(strokes: list[list[list[float]]], ok: bool) -> None:
    from jini.policies.signatures import valid_drawing

    assert (valid_drawing(strokes) is None) is ok


def test_typed_fields_are_checked_and_automatic_ones_are_filled_by_jini() -> None:
    """Porteur, 18/11/2026 : noms, adresses, numéros, dates… « la meilleure logique »."""
    import uuid as _uuid

    from jini.policies.signatures import Field, auto_values, check_values

    phone, amount, card, name, day = (_uuid.uuid4() for _ in range(5))
    fields = [
        Field(phone, "Téléphone", "phone"),
        Field(amount, "Montant", "number"),
        Field(card, "N° de pièce", "id_number"),
        Field(name, "Nom", "full_name"),
        Field(day, "Date", "signing_date"),
    ]
    good = {str(phone): "+241 77 12 34 56", str(amount): "1 500 000", str(card): "GA-123/45"}
    checked, problem = check_values(fields, good)
    assert problem is None and set(checked) == {phone, amount, card}
    for key, bad in ((phone, "appelez-moi"), (amount, "douze"), (card, "<script>")):
        assert check_values(fields, {**good, str(key): bad})[1]
    # Un champ automatique ne se saisit pas : Jini l'écrit lui-même.
    assert check_values(fields, {**good, str(name): "Quelqu'un d'autre"})[1] == "Champ inconnu"
    assert auto_values(fields, "Awa Test", "awa@example.ga", "18/11/2026") == {
        name: "Awa Test",
        day: "18/11/2026",
    }


def test_an_amount_is_written_in_figures_and_words() -> None:
    import uuid as _uuid

    from jini.policies.signatures import Field, check_values

    price = _uuid.uuid4()
    fields = [Field(price, "Prix", "amount")]
    checked, problem = check_values(fields, {str(price): "1 500 000"})
    assert problem is None
    assert checked[price] == "1 500 000 FCFA (un million cinq cent mille francs CFA)"
    assert check_values(fields, {str(price): "12,50"})[1]  # pas de centimes en FCFA
    assert check_values(fields, {str(price): "0"})[1]


def test_an_external_declares_its_name_an_account_holder_cannot_type_it() -> None:
    """Porteur, 18/11/2026 : Jini ne connaît pas l'identité d'un extérieur ; il confirme son nom."""
    import uuid as _uuid

    from jini.policies.signatures import Field, auto_values, check_values

    name = _uuid.uuid4()
    fields = [Field(name, "Nom", "full_name")]
    # Personne de Jini : le nom vient du profil, toute saisie est refusée.
    assert check_values(fields, {str(name): "Autre"})[1] == "Champ inconnu"
    # Extérieur : nom déclaré (pré-rempli, corrigé au besoin), obligatoire et contrôlé.
    checked, problem = check_values(fields, {str(name): "Awa M. Test"}, declared_name=True)
    assert problem is None and checked == {name: "Awa M. Test"}
    assert check_values(fields, {}, declared_name=True)[1]
    # Le nom déclaré l'emporte sur celui saisi par l'émetteur.
    merged = auto_values(fields, "Awa Test", "", "18/11/2026") | checked
    assert merged[name] == "Awa M. Test"
