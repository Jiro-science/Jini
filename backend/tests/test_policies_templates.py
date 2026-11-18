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


def test_amounts_are_written_in_words_like_in_a_deed() -> None:
    """Porteur, 18/11/2026 : « mettre des montants » ; la somme en chiffres et en lettres."""
    from jini.policies.templates import in_words

    cases = {
        1: "un",
        21: "vingt et un",
        71: "soixante et onze",
        80: "quatre-vingts",
        81: "quatre-vingt-un",
        200: "deux cents",
        280: "deux cent quatre-vingts",
        1000: "mille",
        80_000: "quatre-vingt mille",
        200_000: "deux cent mille",
        1_500_000: "un million cinq cent mille",
        200_000_000: "deux cents millions",
        2_000_000_000: "deux milliards",
    }
    for amount, words in cases.items():
        assert in_words(amount) == words, amount
