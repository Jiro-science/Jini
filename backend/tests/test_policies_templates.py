"""Modèles de documents (§6.H) : variables, remplissage, montants."""

from jini.policies.templates import DEFAULTS, fill, valid_body, variables_of, xaf


def test_default_templates_only_use_their_variables() -> None:
    for template in DEFAULTS.values():
        assert variables_of(template.body) <= set(template.variables), template.key
        assert valid_body(template, template.body) is None


def test_a_new_version_cannot_invent_a_variable() -> None:
    template = DEFAULTS["share_transfer_act"]
    assert valid_body(template, "Texte avec {{ salaire_secret }} et assez long") is not None
    assert valid_body(template, "court") is not None


def test_filling_marks_missing_values() -> None:
    text = fill("Entre {{ seller }} et {{ buyer }}.", {"seller": "Ana"})
    assert text == "Entre Ana et [à compléter]."


def test_amounts_are_grouped_by_thousands() -> None:
    assert xaf(1_000_000) == "1 000 000"
