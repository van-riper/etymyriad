"""Tests for the ETL's on-disk file layout."""

import os
from pathlib import Path

import pytest

from etymyriad import datafiles


def test_staged_path_renames_onto_the_target(tmp_path: Path) -> None:
    """A clean block leaves only the finished file, created dirs included."""
    target = tmp_path / "new" / "out.jsonl"
    with datafiles.staged_path(target) as staged:
        staged.write_text("done\n", encoding="utf-8")
    assert target.read_text(encoding="utf-8") == "done\n"
    assert sorted(path.name for path in target.parent.iterdir()) == [
        "out.jsonl"
    ]


@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_staged_path_leaves_nothing_when_the_block_raises(
    tmp_path: Path, error: type[BaseException]
) -> None:
    """A failed or interrupted write leaves no temp or target file."""
    target = tmp_path / "out.jsonl"

    def _write_then_fail() -> None:
        with datafiles.staged_path(target) as staged:
            staged.write_text("partial", encoding="utf-8")
            raise error

    with pytest.raises(error):
        _write_then_fail()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "name", ["etymyriad-data.jsonl", "etymyriad-data.jsonl.zst"]
)
def test_fields_round_trip_beside_the_data_file(
    tmp_path: Path, name: str
) -> None:
    """A sidecar sits next to its data file and reads back as written."""
    data_file = tmp_path / name
    datafiles.write_fields(data_file, ["word", "senses.tags"])
    assert datafiles.fields_path(data_file).name == (
        "etymyriad-data.fields.json"
    )
    assert datafiles.read_fields(data_file) == {"word", "senses.tags"}


def test_read_fields_is_none_without_a_sidecar(tmp_path: Path) -> None:
    """A dump with no sidecar reports none rather than raising."""
    assert datafiles.read_fields(tmp_path / "dump.jsonl") is None


def _touch_at(path: Path, seconds: int) -> Path:
    path.touch()
    os.utime(path, (seconds, seconds))
    return path


@pytest.mark.parametrize(
    ("edges_seconds", "expected"),
    [
        pytest.param(2_000, True, id="newer"),
        pytest.param(1_000, True, id="equal"),
        pytest.param(999, False, id="older"),
        pytest.param(None, False, id="missing"),
    ],
)
def test_is_current(
    tmp_path: Path, edges_seconds: int | None, *, expected: bool
) -> None:
    """An edge file is current only if it exists and is no older."""
    dump = _touch_at(tmp_path / "dump.jsonl", 1_000)
    edges = tmp_path / "edges.jsonl"
    if edges_seconds is not None:
        _touch_at(edges, edges_seconds)
    assert datafiles.is_current(edges, dump) is expected


def test_raw_dump_path_names_the_dump_date(data_dir: Path) -> None:
    """The raw dump's file name carries the date of the dump it holds."""
    assert datafiles.raw_dump_path("2026-09-02") == (
        data_dir / "wiktextract-data-2026-09-02.jsonl.gz"
    )


def test_local_dump_date_is_none_without_a_raw_dump(data_dir: Path) -> None:
    """A missing data directory or no raw dump in it means nothing local."""
    assert datafiles.local_dump_date() is None
    data_dir.mkdir()
    (data_dir / "etymyriad-data.jsonl.zst").write_text("", encoding="utf-8")
    assert datafiles.local_dump_date() is None


def test_local_dump_date_picks_the_newest_raw_dump(data_dir: Path) -> None:
    """With several raw dumps on disk, the latest date wins."""
    data_dir.mkdir()
    for dump_date in ("2026-06-01", "2026-09-02", "2026-07-15"):
        datafiles.raw_dump_path(dump_date).write_bytes(b"")

    assert datafiles.local_dump_date() == "2026-09-02"


@pytest.mark.parametrize(
    ("edges_seconds", "filtered_seconds", "raw_seconds", "expected"),
    [
        pytest.param(2_000, 1_000, 500, True, id="current"),
        pytest.param(1_000, 2_000, 500, False, id="older-than-filtered-dump"),
        pytest.param(1_000, 500, 2_000, False, id="older-than-raw-dump"),
        pytest.param(1_000, None, None, True, id="no-dump"),
        pytest.param(None, 1_000, 500, False, id="no-edge-file"),
    ],
)
def test_current_edge_file_is_no_older_than_either_dump(
    data_dir: Path,
    edges_seconds: int | None,
    filtered_seconds: int | None,
    raw_seconds: int | None,
    *,
    expected: bool,
) -> None:
    """The default edge file counts only if no dump on disk postdates it."""
    data_dir.mkdir()
    for path, seconds in (
        (datafiles.edges_path(), edges_seconds),
        (datafiles.data_path(), filtered_seconds),
        (datafiles.raw_dump_path("2026-09-02"), raw_seconds),
    ):
        if seconds is not None:
            _touch_at(path, seconds)
    assert datafiles.current_edge_file() == (
        datafiles.edges_path() if expected else None
    )


_PARSED_FIELDS = frozenset({"word", "senses.form_of.word"})


@pytest.mark.parametrize(
    ("dump_name", "sidecar", "expected_error"),
    [
        pytest.param(
            "data/etymyriad-data.jsonl.zst", None, "has no", id="no-sidecar"
        ),
        pytest.param(
            "data/etymyriad-data.jsonl.zst",
            {"word"},
            "(senses.form_of.word)",
            id="missing-field",
        ),
        pytest.param(
            "data/etymyriad-data.jsonl.zst",
            {*_PARSED_FIELDS, "retired"},
            None,
            id="retired-field",
        ),
        pytest.param(
            "old.jsonl", {"word"}, "(senses.form_of.word)", id="old-trim"
        ),
        pytest.param("raw.jsonl.gz", None, None, id="untrimmed-dump"),
        pytest.param("gone.jsonl", "absent", None, id="missing-dump"),
    ],
)
def test_missing_fields_error_names_what_a_trimmed_dump_lacks(
    tmp_path: Path,
    dump_name: str,
    sidecar: set[str] | str | None,
    expected_error: str | None,
) -> None:
    """A trimmed dump is readable only if it kept every parsed field."""
    dump = tmp_path / dump_name
    if sidecar != "absent":
        dump.parent.mkdir(exist_ok=True)
        dump.write_text("", encoding="utf-8")
    if isinstance(sidecar, set):
        datafiles.write_fields(dump, sidecar)

    error = datafiles.missing_fields_error(dump, _PARSED_FIELDS)

    if expected_error is None:
        assert error is None
    else:
        assert error is not None
        assert expected_error in error
        assert "re-run `etymyriad filter`" in error


def test_missing_fields_error_resolves_a_relative_default_dump(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A relative path to the default dump still needs its sidecar."""
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "etymyriad-data.jsonl.zst").write_text("", "utf-8")
    monkeypatch.chdir(tmp_path)

    error = datafiles.missing_fields_error(
        Path("data/etymyriad-data.jsonl.zst"), _PARSED_FIELDS
    )

    assert error is not None


def test_cited_dump_date_needs_a_raw_dump(data_dir: Path) -> None:
    """Citations name the raw dump's date, so there must be one on disk."""
    with pytest.raises(ValueError, match="fetch-dump"):
        datafiles.cited_dump_date()
    data_dir.mkdir()
    datafiles.raw_dump_path("2026-09-02").write_bytes(b"")
    assert datafiles.cited_dump_date() == "2026-09-02"
