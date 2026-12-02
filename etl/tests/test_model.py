"""Tests for the graph model invariants."""

import re
from pathlib import Path

import pytest

from etymyriad.model import (
    EtymEdge,
    RelType,
    SectionClaim,
    Term,
)

_SCHEMA = Path(__file__).resolve().parents[2] / "db" / "schema.sql"


def test_term_rejects_out_of_range_section() -> None:
    """A section outside SMALLINT range is rejected."""
    with pytest.raises(ValueError, match="section"):
        Term("en", "bank", section=-1)
    with pytest.raises(ValueError, match="section"):
        Term("en", "bank", section=40_000)


def test_term_key_ignores_section_and_variety() -> None:
    """Node identity is the (lang_code, headword) pair alone."""
    plain = Term("la", "aqua")
    cited = Term("la", "aqua", section=2, variety_code="la-lat")
    assert plain.key == cited.key == ("la", "aqua")


def test_edge_requires_an_anchor() -> None:
    """An edge with no anchor is rejected (every edge is cited)."""
    with pytest.raises(ValueError, match="anchor"):
        EtymEdge(Term("la", "aqua"), Term("en", "aqua"), RelType.BORROWED)


def test_reltype_values_mirror_sql_enum() -> None:
    """RelType's members must match edge_type in db/schema.sql exactly."""
    schema = _SCHEMA.read_text()
    enum_body = re.search(
        r"CREATE TYPE edge_type AS ENUM \((.*?)\);", schema, re.DOTALL
    )
    assert enum_body is not None, "edge_type enum not found in schema.sql"
    sql_values = set(re.findall(r"'(\w+)'", enum_body.group(1)))

    assert {member.value for member in RelType} == sql_values


def test_section_claim_needs_a_numbered_section() -> None:
    """A claim ties a link to Etymology N, so N can't be 0."""
    with pytest.raises(ValueError, match="numbered section"):
        SectionClaim(Term("en", "or"), wiktionary_id="conj")


@pytest.mark.parametrize(
    ("wiktionary_id", "listed", "reading"),
    [
        pytest.param(None, None, None, id="none"),
        pytest.param("conj", Term("en", "nor"), None, id="id and listed"),
        pytest.param("conj", None, "麻", id="id and reading"),
    ],
)
def test_section_claim_states_exactly_one_thing(
    wiktionary_id: str | None, listed: Term | None, reading: str | None
) -> None:
    """A claim is one declared id, one listed term, or one reading."""
    with pytest.raises(ValueError, match="exactly one"):
        SectionClaim(
            Term("en", "or", section=1),
            wiktionary_id=wiktionary_id,
            listed=listed,
            reading=reading,
        )
