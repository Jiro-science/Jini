"""Montants (§6.H) : en chiffres et en lettres."""

from jini.policies.amounts import in_words, xaf


def test_amounts_are_grouped_by_thousands() -> None:
    assert xaf(1_000_000) == "1 000 000"


def test_amounts_are_written_in_words_like_in_a_deed() -> None:
    """Porteur, 18/11/2026 : « mettre des montants » ; la somme en chiffres et en lettres."""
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
