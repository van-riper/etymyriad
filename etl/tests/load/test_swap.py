"""Tests for the atomic blue/green schema swap."""

import time
from contextlib import nullcontext

import psycopg
import psycopg.errors
import pytest

from etymyriad.load._schema import _TARGET_SCHEMA
from etymyriad.load._swap import _swap_schemas


@pytest.mark.parametrize(
    ("release_lock", "expected"),
    [
        pytest.param(True, ("public", 1), id="lock-released"),
        pytest.param(False, ("loading", 2), id="lock-held-throughout"),
    ],
)
def test_swap_schemas_retries_a_lock_timeout(
    db_url: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    *,
    release_lock: bool,
    expected: tuple[str, int],
) -> None:
    """A lock timeout is retried, and the third in a row fails the swap."""
    marker_schema, retries = expected
    outcome = (
        nullcontext()
        if release_lock
        else pytest.raises(psycopg.errors.LockNotAvailable)
    )
    sleeps_seconds: list[float] = []
    with psycopg.connect(db_url, autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {_TARGET_SCHEMA}")
        connection.execute(f"CREATE TABLE {_TARGET_SCHEMA}.marker (gen int)")
        connection.execute("CREATE TABLE public.held (id int)")
        with psycopg.connect(db_url) as blocker:
            blocker.execute("LOCK TABLE public.held IN ACCESS EXCLUSIVE MODE")

            def _sleep(seconds: float) -> None:
                sleeps_seconds.append(seconds)
                if release_lock:
                    blocker.rollback()

            monkeypatch.setattr(time, "sleep", _sleep)
            with outcome:
                _swap_schemas(connection)
        row = connection.execute(
            "SELECT relnamespace::regnamespace::text FROM pg_class"
            " WHERE relname = 'marker'"
        ).fetchone()
    assert row == (marker_schema,)
    assert len(sleeps_seconds) == retries
    assert len(caplog.records) == retries
