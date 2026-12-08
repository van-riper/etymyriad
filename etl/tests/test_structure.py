"""Checks that keep the ETL's source layout from drifting."""

import ast
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator

_SOURCE = Path(__file__).resolve().parents[1] / "src" / "etymyriad"
_MODULES = sorted(_SOURCE.rglob("*.py"))


def _uses_of_later_definitions(tree: ast.Module) -> Iterator[str]:
    """Yield each use of a module-level name defined below its user.

    Yields:
        "line: user uses name" for each such use.
    """
    definitions = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.ClassDef)
    ]
    positions = {node.name: index for index, node in enumerate(definitions)}
    for index, definition in enumerate(definitions):
        for statement in definition.body:
            for node in ast.walk(statement):
                if (
                    isinstance(node, ast.Name)
                    and positions.get(node.id, -1) > index
                ):
                    yield f"{node.lineno}: {definition.name} uses {node.id}"


@pytest.mark.parametrize(
    "path", _MODULES, ids=[str(p.relative_to(_SOURCE)) for p in _MODULES]
)
def test_a_definition_uses_only_names_defined_above_it(path: Path) -> None:
    """Helpers come first, so a file reads from its parts to its entry."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assert list(_uses_of_later_definitions(tree)) == []
