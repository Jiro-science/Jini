"""Montants en FCFA, en chiffres et en toutes lettres, comme dans un acte (SPEC §6.H, ADR-0046).

Interface pure ; tests/test_policies_amounts.py en est la spécification.
"""


def xaf(amount: int) -> str:
    """Montant en FCFA, séparateur de milliers à la gabonaise (espace)."""
    return f"{amount:,}".replace(",", " ")


_UNITS = (
    "zéro",
    "un",
    "deux",
    "trois",
    "quatre",
    "cinq",
    "six",
    "sept",
    "huit",
    "neuf",
    "dix",
    "onze",
    "douze",
    "treize",
    "quatorze",
    "quinze",
    "seize",
    "dix-sept",
    "dix-huit",
    "dix-neuf",
)
_TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _below_hundred(n: int) -> str:
    if n < 20:
        return _UNITS[n]
    tens, unit = divmod(n, 10)
    if tens in (7, 9):  # soixante-dix…, quatre-vingt-dix…
        base = "soixante" if tens == 7 else "quatre-vingt"
        joiner = " et " if (tens == 7 and unit == 1) else "-"
        return f"{base}{joiner}{_UNITS[10 + unit]}"
    if tens == 8:
        return "quatre-vingts" if unit == 0 else f"quatre-vingt-{_UNITS[unit]}"
    if unit == 0:
        return _TENS[tens]
    return f"{_TENS[tens]}{' et ' if unit == 1 else '-'}{_UNITS[unit]}"


def _below_thousand(n: int, final: bool) -> str:
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        head = "cent" if hundreds == 1 else f"{_UNITS[hundreds]} cent"
        # « cents » prend un s s'il termine le nombre (deux cents, mais deux cent mille).
        if hundreds > 1 and rest == 0 and final:
            head += "s"
        parts.append(head)
    if rest:
        words = _below_hundred(rest)
        if words == "quatre-vingts" and not final:
            words = "quatre-vingt"
        parts.append(words)
    return " ".join(parts)


def in_words(amount: int) -> str:
    """Montant en toutes lettres (usage des actes : la somme écrite en chiffres et en lettres)."""
    if amount == 0:
        return "zéro"
    parts = []
    for size, singular, plural in (
        (10**9, "milliard", "milliards"),
        (10**6, "million", "millions"),
    ):
        count, amount = divmod(amount, size)
        if count:
            parts.append(
                # « millions », « milliards » sont des noms : deux cents millions.
                f"{_below_thousand(count, final=True)} {singular if count == 1 else plural}"
            )
    thousands, amount = divmod(amount, 1000)
    if thousands:
        parts.append("mille" if thousands == 1 else f"{_below_thousand(thousands, False)} mille")
    if amount:
        parts.append(_below_thousand(amount, final=True))
    return " ".join(parts)
