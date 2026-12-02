"""Invariants of the committed registry snapshot.

A failure after a re-sync means Wiktionary or Wikidata changed. Check
the live module before editing an expected value here.
"""

from pathlib import Path

from etymyriad.languages import default_registry, resolve_language
from etymyriad.languages._aliases import DRIFT_ALIASES

_INVENTORY = Path(__file__).with_name("fixtures") / "dump_language_codes.txt"
# A malformed template argument, not a language.
_KNOWN_UNRESOLVABLE = frozenset({"g1"})


def test_every_dump_code_resolves() -> None:
    """New drift fails here, before a reload stores unknown codes."""
    inventory = _INVENTORY.read_text(encoding="utf-8").split()
    unresolved = {code for code in inventory if resolve_language(code) is None}
    assert unresolved == _KNOWN_UNRESOLVABLE


def test_drift_aliases_only_cover_removed_codes() -> None:
    """A drift alias may not shadow a code the live data still defines.

    A reassigned code would mean different things in old and new dumps,
    so a re-sync that revives one needs a human to decide, not a silent
    alias.
    """
    registry = default_registry()
    shadowed = {code for code in DRIFT_ALIASES if registry.get(code)}
    assert shadowed == set()
