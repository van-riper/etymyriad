"""End-to-end tests for the `load_edges` orchestrator."""

import logging

import psycopg
import pytest

from etymyriad.load import load_edges
from etymyriad.load._schema import _LOAD_LOCK_KEY
from etymyriad.model import EtymEdge, RelType, Sense, Term

_EDGE = EtymEdge(
    Term("la", "aqua"),
    Term("en", "aqua", senses=(Sense("noun", "water"),)),
    RelType.BORROWED,
    anchor="etymology_templates:0:bor",
)


_MENTION = EtymEdge(
    Term("la", "gutta"),
    Term("en", "drop", senses=(Sense("noun", "x"),)),
    RelType.MENTION,
    anchor="etymology_templates:0:m",
)


def test_load_edges_runs_full_pipeline_and_returns_edge_count(
    db_url: str,
) -> None:
    """One call stages, merges, finalizes, and swaps out the old graph."""
    load_edges(db_url, [_EDGE], dump_date="2026-09-02")
    count = load_edges(
        db_url,
        [
            _EDGE,
            _EDGE,
            Term("en", "con", senses=(Sense("noun", "x"),)),
            _MENTION,
        ],
        dump_date="2026-09-02",
    )
    with psycopg.connect(db_url) as conn:
        headwords = {
            row[0] for row in conn.execute("SELECT headword FROM term")
        }
        pickable = conn.execute(
            """
            SELECT t.headword FROM pickable_term p
            JOIN term t ON t.id = p.term_id
            """
        ).fetchall()
        staging_tables = conn.execute(
            "SELECT count(*) FROM pg_tables WHERE tablename LIKE 'stg_%'"
        ).fetchone()
        schemas = {
            row[0]
            for row in conn.execute(
                "SELECT nspname FROM pg_namespace"
                " WHERE nspname IN ('public', 'public_old', 'loading')"
            )
        }
    assert count == 2
    assert headwords == {"aqua", "con", "drop", "gutta"}
    assert pickable == [("aqua",)]
    assert staging_tables == (0,)
    assert schemas == {"public"}


def test_load_edges_refuses_to_swap_an_empty_graph(db_url: str) -> None:
    """Staging nothing never replaces a live graph."""
    load_edges(db_url, [_EDGE], dump_date="2026-09-02")
    with pytest.raises(ValueError, match="empty graph"):
        load_edges(db_url, [], dump_date="2026-09-02")
    with psycopg.connect(db_url) as conn:
        row = conn.execute("SELECT count(*) FROM term").fetchone()
    assert row == (2,)


def test_load_edges_rejects_a_concurrent_run(db_url: str) -> None:
    """A second load fails fast instead of racing the first."""
    with psycopg.connect(db_url, autocommit=True) as holder:
        holder.execute("SELECT pg_advisory_lock(%s)", (_LOAD_LOCK_KEY,))
        with pytest.raises(RuntimeError, match="already in progress"):
            load_edges(db_url, [_EDGE], dump_date="2026-09-02")


def test_load_edges_logs_each_slow_step_with_its_duration(
    db_url: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Merge, index, and vacuum steps each log their duration."""
    with caplog.at_level(logging.INFO, logger="etymyriad.load"):
        load_edges(db_url, [_EDGE], dump_date="2026-09-02")
    messages = [record.getMessage() for record in caplog.records]
    for step in (
        "merge terms",
        "merge edges",
        "build indexes",
        "fill pickable terms",
        "vacuum edge",
        "swap schemas",
    ):
        assert any(m.startswith(f"{step} took ") for m in messages), step
