"""Tests for configuration and DSN handling."""

from typing import TYPE_CHECKING

import pytest

from etymyriad.config import (
    LOCAL_DATABASE_URL,
    Config,
    redact_dsn,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("dsn", "expected"),
    [
        pytest.param(
            "postgresql://etymyriad:s3cret@db.neon.tech:5432/main",
            "postgresql://etymyriad:***@db.neon.tech:5432/main",
            id="neon-password",
        ),
        pytest.param(
            "postgresql://etymyriad:s3cret@db.neon.tech/main",
            "postgresql://etymyriad:***@db.neon.tech/main",
            id="neon-no-port",
        ),
        pytest.param(
            "postgresql://etymyriad@localhost:5432/main",
            "postgresql://etymyriad@localhost:5432/main",
            id="local-no-password",
        ),
    ],
)
def test_redact_dsn_masks_only_the_password(dsn: str, expected: str) -> None:
    """A DSN's password is masked so it never reaches a log."""
    assert redact_dsn(dsn) == expected


def _base_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u@h/db")


def test_from_env_defaults_database_url_to_local_postgres(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing DATABASE_URL falls back to the standard local dev DB."""
    _base_env(monkeypatch)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert Config.from_env().database_url == LOCAL_DATABASE_URL


@pytest.mark.parametrize(
    "has_dump",
    [
        pytest.param(True, id="filtered-dump"),
        pytest.param(False, id="no-dump"),
    ],
)
def test_from_env_finds_the_filtered_dump(
    data_dir: Path, *, has_dump: bool
) -> None:
    """Config finds the filtered dump, and leaves the path unset without it."""
    dump = data_dir / "etymyriad-data.jsonl"
    if has_dump:
        data_dir.mkdir()
        dump.touch()
    assert Config.from_env().dump_path == (str(dump) if has_dump else None)


def test_repr_omits_database_url() -> None:
    """repr(Config) never echoes the raw DSN."""
    config = Config(
        database_url="postgresql://etymyriad:s3cret@db.neon.tech/main",
        dump_path="data/dump.jsonl",
    )
    assert "s3cret" not in repr(config)
    assert "dump.jsonl" in repr(config)
