"""Checks that keep the ETL's source layout from drifting.

Each check yields "line: what broke" for each break it finds in a
module, given the module's path inside `src/etymyriad`.
"""

import ast
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from etymyriad.languages import resolve_language

if TYPE_CHECKING:
    from collections.abc import Iterator

_TESTS = Path(__file__).resolve().parent
_SOURCE = _TESTS.parent / "src" / "etymyriad"
_MODULES = sorted(_SOURCE.rglob("*.py"))
_TEST_MODULES = sorted(_TESTS.rglob("*.py"))

# Mirrors the boundary table in etl/CLAUDE.md: what each top-level module
# or package may import from the rest of etymyriad.
_ALLOWED_IMPORTS: dict[str, frozenset[str]] = {
    "__init__": frozenset(),
    "datafiles": frozenset(),
    "model": frozenset(),
    "config": frozenset(),
    "edgefile": frozenset({"config", "datafiles", "model"}),
    "languages": frozenset({"config", "model"}),
    "normalize": frozenset({"config", "model", "languages"}),
    "dump": frozenset({"config", "datafiles", "languages", "normalize"}),
    "load": frozenset({"config", "model", "languages"}),
    "crosscheck": frozenset({"config", "model", "languages", "normalize"}),
    "__main__": frozenset({
        "config",
        "crosscheck",
        "datafiles",
        "dump",
        "edgefile",
        "languages",
        "load",
        "model",
        "normalize",
    }),
}


def _uses_of_later_definitions(tree: ast.Module) -> Iterator[str]:
    """Yield each use of a module-level name defined below its user."""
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


def _private_imports(tree: ast.Module) -> Iterator[str]:
    """Yield each `_name` a module imports from another file."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for name in (alias.name for alias in node.names):
                if name.startswith("_") and not name.startswith("__"):
                    yield f"{node.lineno}: imports {name}"


def _private_file_name(path: Path) -> Iterator[str]:
    """Yield a break if a module's file name starts with `_`."""
    if path.name.startswith("_") and not path.name.startswith("__"):
        yield f"1: {path.name} starts with _"


def _etymyriad_imports(tree: ast.Module) -> Iterator[tuple[int, list[str]]]:
    """Yield each etymyriad module a module imports.

    Yields:
        (line, the module's dotted path below `etymyriad`).
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module == "etymyriad":
            modules = [f"etymyriad.{alias.name}" for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules = [node.module]
        else:
            continue
        for module in modules:
            top, *below = module.split(".")
            if top == "etymyriad":
                yield node.lineno, below


def _boundary_breaks(path: Path, tree: ast.Module) -> Iterator[str]:
    """Yield each import that leaves the module's allowed imports."""
    unit = path.parts[0].removesuffix(".py")
    for lineno, parts in _etymyriad_imports(tree):
        target = parts[0]
        if target == unit:
            continue
        if target not in _ALLOWED_IMPORTS[unit]:
            yield f"{lineno}: {unit} imports {target}"
        elif len(parts) > 1:
            yield f"{lineno}: imports {'.'.join(parts)}, past its __init__"


def _is_language_code(node: ast.expr | None) -> bool:
    """Whether a node is a string literal the registry knows as a code.

    Returns:
        True for a literal such as "ko", False for any other node.
    """
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and resolve_language(node.value) is not None
    )


def _compares_a_language(node: ast.Compare) -> bool:
    """Whether a comparison tests a language against a code literal.

    Returns:
        True when one side's name says it holds a language and another
        side is, or holds, a language code literal.
    """
    sides = [node.left, *node.comparators]
    holders = [
        ast.unparse(side)
        for side in sides
        if isinstance(side, ast.Name | ast.Attribute)
    ]
    literals = [
        element
        for side in sides
        for element in (
            side.elts
            if isinstance(side, ast.Tuple | ast.List | ast.Set)
            else [side]
        )
    ]
    return any("lang" in holder for holder in holders) and any(
        map(_is_language_code, literals)
    )


def _language_literals(tree: ast.Module) -> Iterator[str]:
    """Yield each comparison to, or table of, language code literals."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and _compares_a_language(node):
            yield f"{node.lineno}: compares a language to a literal"
        elif isinstance(node, ast.Dict | ast.Set):
            columns = (
                [node.keys, node.values]
                if isinstance(node, ast.Dict)
                else [node.elts]
            )
            if any(
                column and all(map(_is_language_code, column))
                for column in columns
            ):
                yield f"{node.lineno}: a table of language codes"


def _breaks(path: Path, tree: ast.Module) -> list[str]:
    """List each layout rule a source module breaks.

    Returns:
        "rule, line: what broke" for each break.
    """
    checks = {
        "function order": _uses_of_later_definitions(tree),
        "file-private name": _private_imports(tree),
        "file name": _private_file_name(path),
        "package boundary": _boundary_breaks(path, tree),
    }
    is_generic = path.parts[0] != "languages" and (
        path.parts[:2] != ("normalize", "scripts")
    )
    if is_generic:
        checks["language literal"] = _language_literals(tree)
    return [
        f"{rule}, {found}"
        for rule, breaks in checks.items()
        for found in breaks
    ]


@pytest.mark.parametrize(
    ("path", "source", "rules"),
    [
        pytest.param(
            "load/merge.py",
            "def entry():\n    helper()\n\ndef helper():\n    pass\n",
            {"function order"},
            id="entry-above-helper",
        ),
        pytest.param(
            "load/merge.py",
            "from etymyriad.load.schema import _lock_key\n",
            {"file-private name"},
            id="private-import",
        ),
        pytest.param(
            "load/_merge.py", "", {"file name"}, id="underscore-file-name"
        ),
        pytest.param("load/__init__.py", "", set(), id="package-init"),
        pytest.param(
            "load/merge.py",
            "from etymyriad.normalize import normalize\n",
            {"package boundary"},
            id="load-imports-normalize",
        ),
        pytest.param(
            "dump.py",
            "from etymyriad.normalize.terms import has_term\n",
            {"package boundary"},
            id="past-another-init",
        ),
        pytest.param(
            "dump.py",
            "from etymyriad import datafiles\nimport etymyriad.normalize\n",
            set(),
            id="allowed-imports",
        ),
        pytest.param(
            "normalize/edges.py",
            "from etymyriad.normalize.terms import has_term\n",
            set(),
            id="own-package-module",
        ),
        pytest.param(
            "normalize/edges.py",
            "korean = term.lang_code == 'ko'\n",
            {"language literal"},
            id="compares-a-language",
        ),
        pytest.param(
            "normalize/edges.py",
            "cjk = lang_code in ('ja', 'ko')\n",
            {"language literal"},
            id="compares-to-languages",
        ),
        pytest.param(
            "load/merge.py",
            "WEIGHTS = {'ja': 1, 'ko': 2}\n",
            {"language literal"},
            id="table-keyed-by-language",
        ),
        pytest.param(
            "normalize/templates.py",
            "BOXES = {'ar-rootbox': 'ar'}\n",
            {"language literal"},
            id="table-of-languages",
        ),
        pytest.param(
            "normalize/edges.py",
            "CJK = {'ja', 'ko', 'zh'}\n",
            {"language literal"},
            id="set-of-languages",
        ),
        pytest.param(
            "normalize/edges.py",
            "RULES = {'af': 1, 'suffix': 2}\nnamed = lang_code != ''\n",
            set(),
            id="no-language-named",
        ),
        pytest.param(
            "normalize/scripts/cjk.py",
            "korean = term.lang_code == 'ko'\n",
            set(),
            id="script-module",
        ),
        pytest.param(
            "languages/aliases.py",
            "ALIASES = {'ko': 'kor'}\n",
            set(),
            id="registry-module",
        ),
    ],
)
def test_a_module_breaking_a_rule_fails_its_check(
    path: str, source: str, rules: set[str]
) -> None:
    """Each check catches a module written to break its rule."""
    breaks = _breaks(Path(path), ast.parse(source))
    assert {found.split(",", 1)[0] for found in breaks} == rules


@pytest.mark.parametrize(
    "path", _MODULES, ids=[str(p.relative_to(_SOURCE)) for p in _MODULES]
)
def test_a_source_module_keeps_the_layout_rules(path: Path) -> None:
    """Every source module passes every layout check."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assert _breaks(path.relative_to(_SOURCE), tree) == []


def test_a_test_imports_no_file_private_name() -> None:
    """A test that imports a `_name` pins a file's internals."""
    breaks = [
        f"{path.relative_to(_TESTS)}:{found}"
        for path in _TEST_MODULES
        for found in _private_imports(
            ast.parse(path.read_text(encoding="utf-8"))
        )
    ]
    assert breaks == []
