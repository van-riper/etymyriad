"""Tests for the JSONL streaming layer."""

import gzip
import logging
from typing import TYPE_CHECKING

import pytest

from etymyriad.parse import stream_entries

if TYPE_CHECKING:
    from pathlib import Path


def _write(path: Path, *lines: str) -> Path:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_stream_reads_gzip_dump(tmp_path: Path) -> None:
    """A .gz-suffixed dump is transparently decompressed."""
    dump = tmp_path / "dump.jsonl.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as handle:
        handle.write(
            '{"word": "alpha", "lang_code": "en"}\n'
            '{"word": "beta", "lang_code": "en"}\n'
        )
    words = [entry.word for entry in stream_entries(dump)]
    assert words == ["alpha", "beta"]


@pytest.mark.parametrize(
    ("line", "expected_warnings"),
    [
        pytest.param(
            "this is not json",
            ["skipping malformed JSONL at line 2"],
            id="not-json",
        ),
        pytest.param(
            '{"lang_code": "en"}',
            ["skipping malformed entry at line 2"],
            id="missing-word",
        ),
        pytest.param(
            '{"word": "etymology"}',
            ["skipping malformed entry at line 2"],
            id="missing-lang-code",
        ),
        pytest.param(
            '{"word": "", "lang_code": "en"}',
            ["skipping malformed entry at line 2"],
            id="empty-word",
        ),
        pytest.param(
            '{"word": "etymology", "lang_code": ""}',
            ["skipping malformed entry at line 2"],
            id="empty-lang-code",
        ),
        pytest.param(
            '{"title": "point of the compass", "redirect": "compass point", '
            '"pos": "hard-redirect"}',
            [],
            id="point-of-the-compass-redirect",
        ),
        pytest.param("", [], id="blank-line"),
    ],
)
def test_stream_skips_a_line_naming_no_entry(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    line: str,
    expected_warnings: list[str],
) -> None:
    """A line naming no entry is skipped, with a warning unless it is benign."""
    dump = _write(
        tmp_path / "dump.jsonl",
        '{"word": "alpha", "lang_code": "en"}',
        line,
        '{"word": "beta", "lang_code": "en"}',
    )
    with caplog.at_level(logging.WARNING):
        words = [entry.word for entry in stream_entries(dump)]
    assert words == ["alpha", "beta"]
    assert [
        (record.levelno, record.getMessage().split(":")[0])
        for record in caplog.records
    ] == [(logging.WARNING, message) for message in expected_warnings]
