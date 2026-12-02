"""Tests for streaming terms and edges into the staging tables."""

from pathlib import Path

import psycopg
import pytest

from etymyriad.load._schema import _rebuild_schema
from etymyriad.load._staging import _stage_items
from etymyriad.model import Sense, Term

_SCHEMA_SQL_PATH = Path(__file__).resolve().parents[3] / "db" / "schema.sql"


def _rebuild(db_url: str) -> None:
    schema_sql = _SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    with psycopg.connect(db_url, autocommit=True) as conn:
        _rebuild_schema(conn.cursor(), schema_sql)


def test_rejects_a_term_with_two_senses(db_url: str) -> None:
    """Staging refuses a term that carries more than one sense."""
    _rebuild(db_url)
    term = Term("en", "a", senses=(Sense("noun", "x"), Sense("verb", "y")))
    with pytest.raises(ValueError, match="senses"):
        _stage_items(db_url, [term])
