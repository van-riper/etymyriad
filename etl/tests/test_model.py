"""Tests for the graph model invariants."""

import re
from pathlib import Path

import pytest

from etymyriad.model import (
    EtymEdge,
    RelationKind,
    RelType,
    SectionClaim,
    SemanticRelation,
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


def test_relation_kind_values_mirror_sql_enum() -> None:
    """RelationKind's members must match relation_kind in schema.sql."""
    enum_body = re.search(
        r"CREATE TYPE relation_kind AS ENUM \((.*?)\);",
        _SCHEMA.read_text(),
        re.DOTALL,
    )
    assert enum_body is not None, "relation_kind enum not found in schema.sql"
    sql_values = set(re.findall(r"'(\w+)'", enum_body.group(1)))

    assert {member.value for member in RelationKind} == sql_values


def test_relation_requires_an_anchor() -> None:
    """A relation with no anchor is rejected (every relation is cited)."""
    with pytest.raises(ValueError, match="anchor"):
        SemanticRelation(
            Term("en", "big"),
            Term("en", "large"),
            RelationKind.SYNONYM,
            anchor="",
        )


@pytest.mark.parametrize(
    ("section", "wiktionary_id", "listed", "reading", "error"),
    [
        pytest.param(
            0, "conj", None, None, "numbered section", id="unnumbered"
        ),
        pytest.param(1, None, None, None, "exactly one", id="none"),
        pytest.param(
            1,
            "conj",
            Term("en", "nor"),
            None,
            "exactly one",
            id="id-and-listed",
        ),
        pytest.param(1, "conj", None, "麻", "exactly one", id="id-and-reading"),
    ],
)
def test_section_claim_rejects_an_invalid_claim(
    section: int,
    wiktionary_id: str | None,
    listed: Term | None,
    reading: str | None,
    error: str,
) -> None:
    """A claim ties one id, listed term, or reading to Etymology N > 0."""
    with pytest.raises(ValueError, match=error):
        SectionClaim(
            Term("en", "or", section=section),
            wiktionary_id=wiktionary_id,
            listed=listed,
            reading=reading,
        )
