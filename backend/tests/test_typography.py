"""Typographie des textes affichés (demande du porteur, 24 décembre 2026) : une espace insécable
avant « ? », « ! », « : » et « ; », pour qu'ils ne passent jamais seuls à la ligne. L'interface a le
même contrôle (`frontend/typography.mjs`). Les docstrings et les commentaires ne sont pas affichés.
"""

import ast
import re
from collections.abc import Iterator
from pathlib import Path

SOURCES = Path(__file__).parents[1] / "src" / "jini"
# Le second cas suit une valeur : f"{nom} : …" ou "… " + nom + " : ".
BREAKABLE = re.compile(r"(?:(?<=\S)|\A) (?=[?!:;](?:[\s»)…]|\Z))")


def _texts(tree: ast.AST) -> Iterator[ast.Constant]:
    silent = {
        id(statement.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        for statement in node.body
        if isinstance(statement, ast.Expr)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in silent:
                continue
            yield node


def test_the_check_sees_what_it_must() -> None:
    for text in ("Pourquoi ?", "Refus : motif", " : ", "« Quoi ! »", "un ; deux"):
        assert BREAKABLE.search(text), text
    for text in ("Pourquoi\u00a0?", "WHERE id = :id", "8:30", "a ?b"):
        assert not BREAKABLE.search(text), text


def test_a_sign_never_starts_a_line_alone() -> None:
    found = [
        f"{path.relative_to(SOURCES).as_posix()}:{text.lineno}: {text.value.strip()[:80]}"
        for path in sorted(SOURCES.rglob("*.py"))
        for text in _texts(ast.parse(path.read_text("utf-8")))
        if BREAKABLE.search(text.value)
    ]
    assert not found, "Espace insécable (U+00A0) attendue :\n" + "\n".join(found)
