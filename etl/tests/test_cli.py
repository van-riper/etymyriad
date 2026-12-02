"""Tests for the command-line entry point."""

import gzip
import json
import logging
import os
from itertools import starmap
from typing import TYPE_CHECKING, NamedTuple

import psycopg
import pytest

from etymyriad import datafiles
from etymyriad.__main__ import main
from etymyriad.edgefile import write_edges
from etymyriad.model import EtymEdge, RelType, Term
from etymyriad.normalize import field_paths

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

_FRIJAZ_ENTRY = (
    '{"word": "frijaz", "lang_code": "gem-pro", "pos": "adj", '
    '"senses": [{"glosses": ["free"]}], '
    '"etymology_templates": [{"name": "inh", "args": '
    '{"1": "gem-pro", "2": "ine-pro", "3": "*priH\\u00f3s"}}]}\n'
)
_INHERITED_EDGE = EtymEdge(
    src=Term("la", "aqua"),
    dst=Term("es", "agua"),
    rel_type=RelType.INHERITED,
    anchor="aqua",
)
_SERVED_DUMP_DATE = "2026-06-01"
_AQUA_ENTRY = '{"word": "aqua", "lang_code": "la"}\n'


@pytest.fixture
def downloads() -> list[Path]:
    """Record the raw dumps the CLI "downloads".

    Returns:
        A list that gains the destination of each download.
    """
    return []


@pytest.fixture(autouse=True)
def _offline_kaikki(
    monkeypatch: pytest.MonkeyPatch, downloads: list[Path]
) -> None:
    """Answer the CLI's kaikki.org lookups without the network."""
    monkeypatch.setattr(
        "etymyriad.__main__.served_dump_date",
        lambda _client: _SERVED_DUMP_DATE,
    )

    def _download(_client: object, destination: Path) -> None:
        downloads.append(destination)
        destination.parent.mkdir(exist_ok=True)
        destination.write_bytes(gzip.compress(_AQUA_ENTRY.encode()))

    monkeypatch.setattr("etymyriad.__main__.download_raw_dump", _download)


@pytest.fixture
def local_raw_dump(data_dir: Path) -> Path:
    """Put the raw dump that dates citations on disk.

    Returns:
        The raw dump's path, dated like the page the CLI stubs serve.
    """
    data_dir.mkdir(exist_ok=True)
    raw = datafiles.raw_dump_path(_SERVED_DUMP_DATE)
    raw.write_bytes(b"")
    return raw


def _no_dump_date(_client: object) -> str:
    """Stand in for a kaikki.org page that names no dump date.

    Raises:
        ValueError: Always, as `served_dump_date` does for such a page.
    """
    msg = "https://kaikki.org/dictionary/rawdata.html names no dump date"
    raise ValueError(msg)


def _stub_load_edges(
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[list[EtymEdge | Term], dict[str, object]]]:
    """Replace the CLI's `load_edges` with a recorder.

    Returns:
        A list that gains one (consumed edges, kwargs) pair per call.
    """
    calls: list[tuple[list[EtymEdge | Term], dict[str, object]]] = []

    def _fake(
        _url: str, edges: Iterable[EtymEdge | Term], **kwargs: object
    ) -> int:
        consumed = list(edges)
        calls.append((consumed, kwargs))
        return len(consumed)

    monkeypatch.setattr("etymyriad.__main__.load_edges", _fake)
    return calls


def _set_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u@h/db")


@pytest.mark.usefixtures("local_raw_dump")
def test_load_failure_redacts_dsn_from_log(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failed load logs its error without leaking the DSN password."""
    dsn = "postgresql://etymyriad:s3cret@db.neon.tech/main"
    edges = tmp_path / "edges.jsonl"
    write_edges(edges, [])
    monkeypatch.setenv("DATABASE_URL", dsn)

    def _boom(*_args: object, **_kwargs: object) -> int:
        msg = f"connection failed: {dsn}"
        raise psycopg.OperationalError(msg)

    monkeypatch.setattr("etymyriad.__main__.load_edges", _boom)

    with caplog.at_level(logging.ERROR):
        code = main(["load", "--edges", str(edges)])

    assert code == 1
    assert "s3cret" not in caplog.text


def test_filter_writes_the_default_file_of_trimmed_entries(
    tmp_path: Path, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`filter` keeps in-scope entries, trimmed, in the default file."""
    dump = tmp_path / "combined.jsonl"
    dump.write_text(
        '{"word": "etymology", "lang_code": "en", "translations": []}\n'
        '{"word": "水", "lang_code": "ja"}\n'
        '{"word": "zz", "lang_code": "xx-nonexistent"}\n'
        '{"word": "aqua", "lang_code": "la"}\n',
        encoding="utf-8",
    )
    _set_env(monkeypatch)

    assert main(["filter", "--input", str(dump)]) == 0

    sidecar, output = sorted(data_dir.glob("etymyriad-data.*"))
    assert sidecar.name.endswith(".fields.json")
    assert json.loads(sidecar.read_text(encoding="utf-8")) == sorted(
        field_paths()
    )
    assert output == data_dir / "etymyriad-data.jsonl"
    lines = output.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [
        {"word": "etymology", "lang_code": "en"},
        {"word": "水", "lang_code": "ja"},
        {"word": "aqua", "lang_code": "la"},
    ]


@pytest.mark.usefixtures("data_dir")
def test_filter_logs_the_codes_it_drops(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Entries whose code does not resolve are counted per code."""
    dump = tmp_path / "combined.jsonl"
    dump.write_text(
        '{"word": "a", "lang_code": "xx-nonexistent"}\n'
        '{"word": "b", "lang_code": "xx-nonexistent"}\n'
        '{"word": "c", "lang_code": "la"}\n',
        encoding="utf-8",
    )
    _set_env(monkeypatch)

    with caplog.at_level(logging.WARNING):
        assert main(["filter", "--input", str(dump)]) == 0

    assert "dropped 2 entries" in caplog.text
    assert "xx-nonexistent: 2" in caplog.text


def test_filter_writes_compact_utf8_lines(
    tmp_path: Path, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kept entries are written without spaces or escaped non-ASCII."""
    dump = tmp_path / "combined.jsonl"
    dump.write_text('{"word": "ἄκρος", "lang_code": "grc"}\n', encoding="utf-8")
    _set_env(monkeypatch)

    assert main(["filter", "--input", str(dump)]) == 0

    output = data_dir / "etymyriad-data.jsonl"
    assert output.read_text(encoding="utf-8") == (
        '{"word":"ἄκρος","lang_code":"grc"}\n'
    )


def test_filter_can_refilter_the_filtered_dump_in_place(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With one output path, re-filtering reads, then replaces, the file."""
    dump = _filtered_dump(data_dir, field_paths())
    _set_env(monkeypatch)

    assert main(["filter", "--input", str(dump)]) == 0

    lines = dump.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["word"] for line in lines] == ["frijaz"]


@pytest.mark.parametrize("command", ["parse", "normalize", "crosscheck"])
def test_readers_exit_2_without_a_dump(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: str,
) -> None:
    """With no filtered file, readers say how to make one."""
    _set_env(monkeypatch)

    assert main([command]) == 2

    err = capsys.readouterr().err
    assert "etymyriad filter" in err
    assert "WIKTEXTRACT_DUMP" not in err


def test_parse_defaults_to_the_filtered_dump(
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Readers take data/etymyriad-data.jsonl."""
    data_dir.mkdir()
    (data_dir / "etymyriad-data.jsonl").write_text(
        '{"word": "a", "lang_code": "en"}\n{"word": "b", "lang_code": "en"}\n',
        encoding="utf-8",
    )
    _set_env(monkeypatch)

    assert main(["parse"]) == 0

    assert "parsed 2 entries" in capsys.readouterr().out


_EDGE_FILE_CHOICES = pytest.mark.parametrize(
    "edges_name",
    [
        pytest.param(None, id="default"),
        pytest.param("edges.jsonl", id="edges-flag"),
    ],
)


@_EDGE_FILE_CHOICES
def test_normalize_writes_the_edge_file(
    tmp_path: Path,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    edges_name: str | None,
) -> None:
    """`normalize` writes the edge file it is given, or the default one."""
    _filtered_dump(data_dir, field_paths())
    edges = tmp_path / (edges_name or "data/etymyriad-edges.jsonl")
    flag = [] if edges_name is None else ["--edges", str(edges)]
    _set_env(monkeypatch)

    assert main(["normalize", *flag]) == 0

    assert edges.read_text().strip()


def test_load_passes_edges_and_the_local_dump_date_to_the_loader(
    tmp_path: Path,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """`load` streams the edge file, dated by the raw dump, with no network."""
    calls = _stub_load_edges(monkeypatch)
    _set_env(monkeypatch)
    monkeypatch.setenv("WIKTEXTRACT_DUMP_DATE", "2001-01-01")
    monkeypatch.setattr("etymyriad.__main__.served_dump_date", _no_dump_date)
    data_dir.mkdir()
    datafiles.raw_dump_path("2026-09-02").write_bytes(b"")
    edges = tmp_path / "edges.jsonl"
    write_edges(edges, [_INHERITED_EDGE])

    with caplog.at_level(logging.INFO):
        assert main(["load", "--edges", str(edges)]) == 0

    assert calls == [([_INHERITED_EDGE], {"dump_date": "2026-09-02"})]
    assert "dated 2026-09-02" in caplog.text


@pytest.mark.usefixtures("local_raw_dump")
def test_load_prints_rel_type_breakdown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The load subcommand reports edge counts broken down by rel_type."""
    _stub_load_edges(monkeypatch)
    _set_env(monkeypatch)
    edges = tmp_path / "edges.jsonl"
    borrowed = EtymEdge(
        src=Term("en", "water"),
        dst=Term("de", "Wasser"),
        rel_type=RelType.BORROWED,
        anchor="water",
    )
    write_edges(edges, [_INHERITED_EDGE, _INHERITED_EDGE, borrowed])

    assert main(["load", "--edges", str(edges)]) == 0

    out = capsys.readouterr().out
    assert "inherited: 2" in out
    assert "borrowed: 1" in out


@pytest.mark.usefixtures("local_raw_dump")
def test_load_reports_merged_edges_against_staged_edges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The total is the loader's edge count, not every staged item."""

    def _fake(_url: str, items: Iterable[object], **_kwargs: object) -> int:
        list(items)
        return 1

    monkeypatch.setattr("etymyriad.__main__.load_edges", _fake)
    _set_env(monkeypatch)
    edges = tmp_path / "edges.jsonl"
    write_edges(edges, [_INHERITED_EDGE, _INHERITED_EDGE, Term("en", "con")])

    assert main(["load", "--edges", str(edges)]) == 0

    assert "loaded 1 edges from 2 staged" in capsys.readouterr().out


def test_load_exits_1_before_loading_without_a_raw_dump(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With no raw dump to name a date, `load` stops before Postgres."""
    calls = _stub_load_edges(monkeypatch)
    _set_env(monkeypatch)
    edges = tmp_path / "edges.jsonl"
    write_edges(edges, [_INHERITED_EDGE])

    with caplog.at_level(logging.ERROR):
        assert main(["load", "--edges", str(edges)]) == 1

    assert calls == []
    assert "fetch-dump" in caplog.text


def test_all_reads_the_dump_date_before_normalizing(
    tmp_path: Path, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Offline, `all` fails fast instead of after a long normalize."""
    _stub_load_edges(monkeypatch)
    _filtered_dump(data_dir, field_paths())
    _set_env(monkeypatch)
    monkeypatch.setattr("etymyriad.__main__.served_dump_date", _no_dump_date)
    edges = tmp_path / "e.jsonl"

    assert main(["all", "--edges", str(edges)]) == 1

    assert not edges.exists()


@_EDGE_FILE_CHOICES
def test_all_normalizes_into_the_edge_file_and_loads_it(
    tmp_path: Path,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    edges_name: str | None,
) -> None:
    """`all` writes the given or default edge file, then loads it."""
    calls = _stub_load_edges(monkeypatch)
    _filtered_dump(data_dir, field_paths())
    edges = tmp_path / (edges_name or "data/etymyriad-edges.jsonl")
    flag = [] if edges_name is None else ["--edges", str(edges)]
    _set_env(monkeypatch)

    assert main(["all", *flag]) == 0

    assert edges.read_text().strip()
    assert calls[0][0]
    assert calls[0][1] == {"dump_date": "2026-06-01"}


def test_fetch_dump_downloads_and_prints_the_path(
    downloads: list[Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """With nothing local, `fetch-dump` downloads and names the file."""
    assert main(["fetch-dump"]) == 0

    raw = datafiles.raw_dump_path(_SERVED_DUMP_DATE)
    assert downloads == [raw]
    assert capsys.readouterr().out.strip() == str(raw)


def test_fetch_dump_keeps_a_current_local_dump(
    downloads: list[Path],
    data_dir: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A local dump dated like the page is not downloaded again."""
    data_dir.mkdir()
    raw = datafiles.raw_dump_path(_SERVED_DUMP_DATE)
    raw.write_bytes(b"")

    assert main(["fetch-dump"]) == 0

    assert downloads == []
    assert capsys.readouterr().out.strip() == str(raw)


def test_fetch_dump_fails_when_the_served_dump_moves_mid_download(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A dump swapped during the download is deleted, not kept as old."""
    dates = iter([_SERVED_DUMP_DATE, "2026-06-08"])
    monkeypatch.setattr(
        "etymyriad.__main__.served_dump_date", lambda _client: next(dates)
    )

    assert main(["fetch-dump"]) == 1

    assert "2026-06-08" in caplog.text
    assert not datafiles.raw_dump_path(_SERVED_DUMP_DATE).exists()


@pytest.mark.parametrize(
    "local_raw_date",
    [
        pytest.param(None, id="nothing-local"),
        pytest.param("2026-05-01", id="served-dump-newer"),
    ],
)
def test_all_downloads_and_filters_the_served_dump(
    downloads: list[Path],
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    local_raw_date: str | None,
) -> None:
    """With no local dump or an older one, `all` fetches and filters."""
    calls = _stub_load_edges(monkeypatch)
    if local_raw_date is not None:
        local = _filtered_dump(data_dir, field_paths(), raw_date=local_raw_date)
        _age(local, 1_000)
    _set_env(monkeypatch)

    assert main(["all"]) == 0

    assert downloads == [datafiles.raw_dump_path(_SERVED_DUMP_DATE)]
    dump = data_dir / "etymyriad-data.jsonl"
    assert json.loads(dump.read_text(encoding="utf-8"))["word"] == "aqua"
    assert calls


def test_all_refilters_a_filtered_dump_older_than_the_raw_dump(
    downloads: list[Path],
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run cut off after the download resumes at the filter step."""
    _stub_load_edges(monkeypatch)
    dump = _filtered_dump(data_dir, field_paths())
    raw = datafiles.raw_dump_path(_SERVED_DUMP_DATE)
    raw.write_bytes(gzip.compress(_AQUA_ENTRY.encode()))
    _age(dump, 1_000)
    _age(raw, 2_000)
    _set_env(monkeypatch)

    assert main(["all"]) == 0

    assert downloads == []
    assert json.loads(dump.read_text(encoding="utf-8"))["word"] == "aqua"


@_EDGE_FILE_CHOICES
def test_all_reuses_a_current_edge_file(
    tmp_path: Path,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    edges_name: str | None,
) -> None:
    """An edge file written after its dump is loaded without re-parsing."""
    calls = _stub_load_edges(monkeypatch)
    dump = _filtered_dump(
        data_dir, field_paths(), "irrelevant: normalize must not run\n"
    )
    _age(dump, 1_000)
    edges = tmp_path / (edges_name or "data/etymyriad-edges.jsonl")
    write_edges(edges, [_INHERITED_EDGE])
    _age(edges, 2_000)
    flag = [] if edges_name is None else ["--edges", str(edges)]

    def _boom(*_args: object, **_kwargs: object) -> object:
        msg = "normalize must not run when the edge file is current"
        raise AssertionError(msg)

    monkeypatch.setattr("etymyriad.__main__.normalize", _boom)
    _set_env(monkeypatch)

    assert main(["all", *flag]) == 0

    assert calls[0][0] == [_INHERITED_EDGE]


@pytest.mark.parametrize(
    ("flags", "dump_age", "edges_age"),
    [
        pytest.param(["--force-normalize"], 1_000, 2_000, id="force-normalize"),
        pytest.param([], 2_000, 1_000, id="edge-file-older-than-dump"),
    ],
)
def test_all_renormalizes_a_stale_or_forced_edge_file(
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    flags: list[str],
    dump_age: int,
    edges_age: int,
) -> None:
    """`all` re-parses the dump when asked or when the edge file is stale."""
    calls = _stub_load_edges(monkeypatch)
    _age(_filtered_dump(data_dir, field_paths()), dump_age)
    edges = data_dir / "etymyriad-edges.jsonl"
    write_edges(edges, [_INHERITED_EDGE])
    _age(edges, edges_age)
    _set_env(monkeypatch)

    assert main(["all", *flags]) == 0

    assert calls[0][0]
    assert _INHERITED_EDGE not in calls[0][0]


def test_sync_languages_writes_to_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """sync-languages hands its --output path to sync_snapshot."""
    written: list[Path] = []

    def _fake_sync(output: Path, _client: object) -> dict[str, dict]:
        written.append(output)
        return {"languages": {}, "families": {}, "varieties": {}}

    monkeypatch.setenv("DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setattr("etymyriad.__main__.sync_snapshot", _fake_sync)

    code = main(["sync-languages", "--output", str(tmp_path / "r.json")])

    assert code == 0
    assert written == [tmp_path / "r.json"]


def _tree_entry(word: str, lang_code: str) -> str:
    return json.dumps({
        "word": word,
        "lang_code": lang_code,
        "etymology_templates": [
            {"name": "etymon", "args": {"2": ":inh", "tree": "1"}}
        ],
    })


_WINE_TREE = {
    "lang": "en",
    "term": "wine",
    "children": [
        {
            "keyword": "inherited",
            "terms": [
                {
                    "lang": "enm",
                    "term": "wyn",
                    "children": [
                        {
                            "keyword": "inherited",
                            "terms": [
                                {
                                    "lang": "ang",
                                    "term": "wīn",
                                    "children": [],
                                }
                            ],
                        }
                    ],
                }
            ],
        }
    ],
}


@pytest.mark.parametrize(
    ("tree", "expected_lines"),
    [
        pytest.param(
            _WINE_TREE,
            [
                "wine (en): ang:wīn -> enm:wyn (inherited)",
                "checked 1 trees: 2 edges, 1 missing",
            ],
            id="en-wine",
        ),
        pytest.param(
            None, ["checked 0 trees: 0 edges, 0 missing"], id="no-tree"
        ),
    ],
)
def test_crosscheck_reports_tree_edges_the_graph_lacks(
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tree: object,
    expected_lines: list[str],
) -> None:
    """Trees fetched as of the local dump list the edges the graph lacks."""
    _filtered_dump(
        data_dir,
        field_paths(),
        _tree_entry("wine", "en")
        + "\n"
        + json.dumps({"word": "water", "lang_code": "en"})
        + "\n",
    )
    datafiles.raw_dump_path("2026-09-02").write_bytes(b"")
    edges = data_dir / "edges.jsonl"
    write_edges(
        edges,
        [
            EtymEdge(
                src=Term("enm", "wyn"),
                dst=Term("en", "wine"),
                rel_type=RelType.INHERITED,
                anchor="a",
            )
        ],
    )
    dates: list[str] = []

    def _fake_fetch(
        _client: object, _headword: str, _lang: str, dump_date: str
    ) -> object:
        dates.append(dump_date)
        return tree

    monkeypatch.setattr("etymyriad.__main__.fetch_tree", _fake_fetch)
    monkeypatch.setattr(
        "etymyriad.__main__.edited_after_dump", lambda *_args: False
    )
    monkeypatch.setattr("etymyriad.__main__.served_dump_date", _no_dump_date)
    _set_env(monkeypatch)

    exit_code = main(["crosscheck", "--edges", str(edges), "--limit", "5"])

    assert exit_code == 0
    assert capsys.readouterr().out.splitlines() == expected_lines
    assert dates == ["2026-09-02"]


def test_crosscheck_marks_misses_on_pages_edited_after_the_dump(
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Only ancestor pages render as of today, so only they get marked."""
    _filtered_dump(data_dir, field_paths(), _tree_entry("wine", "en") + "\n")
    edges = tmp_path / "edges.jsonl"
    write_edges(edges, [])
    checked_pages: list[tuple[str, str]] = []

    def _fake_edited(
        _client: object, lang_code: str, term: str, _dump_date: str
    ) -> bool:
        checked_pages.append((lang_code, term))
        return True

    monkeypatch.setattr(
        "etymyriad.__main__.fetch_tree", lambda *_args: _WINE_TREE
    )
    monkeypatch.setattr("etymyriad.__main__.edited_after_dump", _fake_edited)
    _set_env(monkeypatch)

    main(["crosscheck", "--edges", str(edges)])

    out = capsys.readouterr().out
    assert checked_pages == [("enm", "wyn")]
    assert "wine (en): enm:wyn -> en:wine (inherited)\n" in out
    assert (
        "wine (en): ang:wīn -> enm:wyn (inherited) [page edited after dump]\n"
    ) in out


def test_crosscheck_samples_each_chosen_language(
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """--lang takes --limit trees per language and names empty ones."""
    _filtered_dump(
        data_dir,
        field_paths(),
        "\n".join(
            starmap(
                _tree_entry,
                [
                    ("cat", "en"),
                    ("kitab", "ar"),
                    ("qalam", "ar"),
                    ("neko", "ja"),
                ],
            )
        )
        + "\n",
    )
    edges = tmp_path / "edges.jsonl"
    write_edges(edges, [])
    fetched: list[tuple[str, str]] = []

    def _fake_fetch(
        _client: object, headword: str, lang_code: str, _dump_date: str
    ) -> None:
        fetched.append((headword, lang_code))

    monkeypatch.setattr("etymyriad.__main__.fetch_tree", _fake_fetch)
    monkeypatch.setattr("etymyriad.__main__.time.sleep", lambda _s: None)
    _set_env(monkeypatch)

    exit_code = main([
        "crosscheck",
        "--edges",
        str(edges),
        "--lang",
        "ar",
        "--lang",
        "zh",
        "--lang",
        "ja",
        "--limit",
        "1",
    ])

    assert exit_code == 0
    assert fetched == [("kitab", "ar"), ("neko", "ja")]
    assert "zh: no trees in the dump" in capsys.readouterr().out


def _age(path: Path, seconds: int) -> Path:
    """Pin a file's modification time.

    Returns:
        The same path.
    """
    os.utime(path, (seconds, seconds))
    return path


class _EdgeFileCase(NamedTuple):
    command: str
    dump_age: int | None
    edges_age: int | None
    raw_age: int | None
    expected_code: int
    expected_loaded: list[list[EtymEdge]]


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            _EdgeFileCase(
                command="load",
                dump_age=1_000,
                edges_age=2_000,
                raw_age=None,
                expected_code=0,
                expected_loaded=[[_INHERITED_EDGE]],
            ),
            id="current",
        ),
        pytest.param(
            _EdgeFileCase(
                command="load",
                dump_age=2_000,
                edges_age=1_000,
                raw_age=None,
                expected_code=2,
                expected_loaded=[],
            ),
            id="older-than-filtered-dump",
        ),
        pytest.param(
            _EdgeFileCase(
                command="load",
                dump_age=500,
                edges_age=1_000,
                raw_age=2_000,
                expected_code=2,
                expected_loaded=[],
            ),
            id="older-than-raw-dump",
        ),
        pytest.param(
            _EdgeFileCase(
                command="load",
                dump_age=None,
                edges_age=1_000,
                raw_age=None,
                expected_code=0,
                expected_loaded=[[_INHERITED_EDGE]],
            ),
            id="no-dump",
        ),
        pytest.param(
            _EdgeFileCase(
                command="load",
                dump_age=1_000,
                edges_age=None,
                raw_age=None,
                expected_code=2,
                expected_loaded=[],
            ),
            id="load-no-edge-file",
        ),
        pytest.param(
            _EdgeFileCase(
                command="crosscheck",
                dump_age=1_000,
                edges_age=None,
                raw_age=None,
                expected_code=2,
                expected_loaded=[],
            ),
            id="crosscheck-no-edge-file",
        ),
    ],
)
def test_edge_readers_take_the_default_edge_file_only_when_current(
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: _EdgeFileCase,
) -> None:
    """A missing or stale default edge file sends the user to normalize."""
    calls = _stub_load_edges(monkeypatch)
    if case.dump_age is None:
        data_dir.mkdir()
        raw = datafiles.raw_dump_path(_SERVED_DUMP_DATE)
        raw.write_bytes(b"")
        _age(raw, 0)
    else:
        _age(_filtered_dump(data_dir, field_paths()), case.dump_age)
    if case.edges_age is not None:
        edges = data_dir / "etymyriad-edges.jsonl"
        write_edges(edges, [_INHERITED_EDGE])
        _age(edges, case.edges_age)
    if case.raw_age is not None:
        raw = datafiles.raw_dump_path("2026-09-02")
        raw.write_bytes(b"")
        _age(raw, case.raw_age)
    _set_env(monkeypatch)

    assert main([case.command]) == case.expected_code

    assert [consumed for consumed, _ in calls] == case.expected_loaded
    if case.expected_code == 2:
        assert "etymyriad normalize" in capsys.readouterr().err


def _filtered_dump(
    data_dir: Path,
    fields: Iterable[str] | None,
    entries: str = _FRIJAZ_ENTRY,
    raw_date: str = _SERVED_DUMP_DATE,
) -> Path:
    """Write the filtered dump, with a sidecar unless fields is None.

    Also writes the raw dump it supposedly came from, older than it.

    Args:
        data_dir: The redirected data directory, created if missing.
        fields: The field paths the sidecar lists, or None for no sidecar.
        entries: The dump's JSONL text.
        raw_date: The date the raw dump on disk carries.

    Returns:
        The dump's path.
    """
    data_dir.mkdir(exist_ok=True)
    dump = data_dir / "etymyriad-data.jsonl"
    dump.write_text(entries, encoding="utf-8")
    if fields is not None:
        datafiles.write_fields(dump, fields)
    raw = datafiles.raw_dump_path(raw_date)
    raw.write_bytes(b"")
    _age(raw, 0)
    return dump


def _data_files(data_dir: Path) -> dict[str, bytes]:
    return {
        path.name: path.read_bytes()
        for path in data_dir.glob("*")
        if path.is_file()
    }


_UNPARSED_FIELD = "senses.form_of.word"


class _FieldsCase(NamedTuple):
    argv: list[str]
    dump_name: str
    fields: frozenset[str] | None
    expected_code: int
    expected_err: str | None


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            _FieldsCase(
                ["normalize"],
                "data/etymyriad-data.jsonl",
                None,
                2,
                "re-run `etymyriad filter`",
            ),
            id="normalize-no-sidecar",
        ),
        pytest.param(
            _FieldsCase(
                ["normalize"],
                "data/etymyriad-data.jsonl",
                field_paths() - {_UNPARSED_FIELD},
                2,
                _UNPARSED_FIELD,
            ),
            id="normalize-missing-field",
        ),
        pytest.param(
            _FieldsCase(
                ["normalize"],
                "data/etymyriad-data.jsonl",
                field_paths() | {"retired_field"},
                0,
                None,
            ),
            id="normalize-retired-field",
        ),
        pytest.param(
            _FieldsCase(
                ["filter", "--input", "old.jsonl"],
                "old.jsonl",
                field_paths() - {_UNPARSED_FIELD},
                2,
                _UNPARSED_FIELD,
            ),
            id="filter-old-trim-missing-field",
        ),
        pytest.param(
            _FieldsCase(
                ["filter", "--input", "data/etymyriad-data.jsonl"],
                "data/etymyriad-data.jsonl",
                None,
                2,
                "re-run `etymyriad filter`",
            ),
            id="filter-relative-default-dump",
        ),
    ],
)
def test_trimmed_dumps_must_keep_every_parsed_field(
    tmp_path: Path,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: _FieldsCase,
) -> None:
    """A trimmed dump is read only if its sidecar lists every parsed field."""
    dump = tmp_path / case.dump_name
    dump.parent.mkdir(exist_ok=True)
    dump.write_text(_FRIJAZ_ENTRY, encoding="utf-8")
    if case.fields is not None:
        datafiles.write_fields(dump, case.fields)
    monkeypatch.chdir(tmp_path)
    _set_env(monkeypatch)
    before = _data_files(data_dir)

    assert main(case.argv) == case.expected_code

    if case.expected_err is not None:
        assert case.expected_err in capsys.readouterr().err
        assert _data_files(data_dir) == before


def test_filter_reports_a_missing_input(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An input that doesn't exist reports not found, not a sidecar."""
    _set_env(monkeypatch)

    with caplog.at_level(logging.ERROR):
        code = main(["filter", "--input", str(tmp_path / "gone.jsonl")])

    assert code == 1
    assert "not found" in caplog.text


def _write_dump_with_unknown_code(tmp_path: Path) -> Path:
    dump = tmp_path / "combined.jsonl"
    dump.write_text(
        '{"word": "a", "lang_code": "xx-nonexistent"}\n'
        '{"word": "c", "lang_code": "la"}\n',
        encoding="utf-8",
    )
    return dump


@pytest.mark.parametrize(
    "log_name",
    [
        pytest.param(None, id="default"),
        pytest.param("elsewhere/run.log", id="log-file-flag"),
    ],
)
def test_run_logs_to_a_file_it_names_first_on_stderr(
    tmp_path: Path,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    log_name: str | None,
) -> None:
    """A run logs to its own file and names it on stderr, not stdout."""
    dump = _write_dump_with_unknown_code(tmp_path)
    flag = [] if log_name is None else ["--log-file", str(tmp_path / log_name)]
    _set_env(monkeypatch)

    assert main([*flag, "filter", "--input", str(dump)]) == 0

    (log_file,) = tmp_path.rglob("*.log")
    expected_log = log_name or "data/logs/filter-*.log"
    assert log_file.relative_to(tmp_path).full_match(expected_log)
    assert "dropped 1 entries" in log_file.read_text(encoding="utf-8")
    assert (data_dir / "logs").exists() is (log_name is None)
    captured = capsys.readouterr()
    assert captured.err.startswith(f"logging to {log_file}\n")
    assert "logging to" not in captured.out


def test_unwritable_log_file_exits_before_any_work(
    tmp_path: Path,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A log path that cannot be opened is a usage error, not a late crash."""
    dump = _write_dump_with_unknown_code(tmp_path)
    blocker = tmp_path / "blocker"
    blocker.write_text("", encoding="utf-8")
    _set_env(monkeypatch)

    code = main([
        "--log-file",
        str(blocker / "run.log"),
        "filter",
        "--input",
        str(dump),
    ])

    assert code == 2
    assert "cannot open log file" in capsys.readouterr().err
    assert not data_dir.exists()
