"""Tests for the edge JSONL intermediate."""

import itertools
import logging
from compression import zstd
from typing import TYPE_CHECKING

import pytest

from etymyriad.edgefile import read_edges, write_edges
from etymyriad.model import (
    EtymEdge,
    RelationKind,
    RelType,
    SectionClaim,
    SemanticRelation,
    Sense,
    Term,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_EDGE = EtymEdge(
    src=Term("la", "aqua", variety_code="la-lat", is_reconstructed=False),
    dst=Term(
        "en",
        "aqua",
        section=2,
        senses=(
            Sense(part_of_speech="noun", gloss="water", tags=("archaic",)),
        ),
    ),
    rel_type=RelType.BORROWED,
    anchor="etymology_templates:0:bor",
    piece_order=None,
    src_wiktionary_id="water",
)
_LONE = Term(
    "en",
    "onomatopoeia",
    senses=(Sense("noun", "a word"),),
    etymology_text="From Ancient Greek.\n",
    categories=("English onomatopoeias",),
)
_RELATION = SemanticRelation(
    lang_code="en",
    src_headword="big",
    dst_headword="large",
    kind=RelationKind.SYNONYM,
    anchor="synonyms:0",
    src_section=2,
)
_ID_CLAIM = SectionClaim(Term("en", "or", section=3), wiktionary_id="gold")
_LISTING_CLAIM = SectionClaim(
    Term("enm", "or", section=1), listed=Term("en", "or")
)
_READING_CLAIM = SectionClaim(Term("ko", "마", section=7), reading="麻")


def test_round_trips_edges_terms_and_claims(tmp_path: Path) -> None:
    """Every kind of item reads back equal, in order."""
    path = tmp_path / "edges.jsonl"
    items = [
        _EDGE,
        _LONE,
        _ID_CLAIM,
        _LISTING_CLAIM,
        _READING_CLAIM,
        _RELATION,
    ]
    assert write_edges(path, items) == 6
    assert list(read_edges(path)) == items


def test_a_zst_edge_file_is_compressed(tmp_path: Path) -> None:
    """A .zst path holds zstd frames that read back equal."""
    path = tmp_path / "edges.jsonl.zst"
    write_edges(path, [_EDGE, _LONE])
    assert len(zstd.decompress(path.read_bytes()).splitlines()) == 2
    assert list(read_edges(path)) == [_EDGE, _LONE]


def test_writes_compact_utf8_lines(tmp_path: Path) -> None:
    """Items are written without spaces or escaped non-ASCII."""
    path = tmp_path / "edges.jsonl"
    write_edges(path, [Term("grc", "ἄκρος")])
    assert path.read_text(encoding="utf-8") == (
        '{"lang_code":"grc","headword":"ἄκρος","section":0,'
        '"is_reconstructed":false,"variety_code":null,"senses":[],'
        '"etymology_text":null,"categories":[],'
        '"redirect_headword":null}\n'
    )


def test_read_edges_skips_blank_lines(tmp_path: Path) -> None:
    """Blank and whitespace-only lines read back as nothing."""
    path = tmp_path / "edges.jsonl"
    write_edges(path, [_EDGE, _LONE])
    first, second = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"\n" + first + b"  \n" + second + b"\n")
    assert list(read_edges(path)) == [_EDGE, _LONE]


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        pytest.param(
            3,
            ["wrote 2 edges (4/sec)", "wrote 3 edges (3/sec)"],
            id="periodic-then-final",
        ),
        pytest.param(
            4,
            ["wrote 2 edges (4/sec)", "wrote 4 edges (4/sec)"],
            id="final-on-the-interval",
        ),
    ],
)
def test_write_edges_logs_progress_with_a_rate(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    count: int,
    expected: list[str],
) -> None:
    """Progress logs every `log_every` lines, then the total once."""
    clock = itertools.count(0.0, 0.5)
    monkeypatch.setattr(
        "etymyriad.edgefile.time.monotonic", lambda: next(clock)
    )

    with caplog.at_level(logging.INFO, logger="etymyriad.edgefile"):
        write_edges(tmp_path / "edges.jsonl", [_EDGE] * count, log_every=2)

    assert [record.getMessage() for record in caplog.records] == expected


def test_write_edges_leaves_nothing_when_the_stream_raises(
    tmp_path: Path,
) -> None:
    """A normalize that dies mid-stream leaves no partial edge file."""

    def _items() -> Iterator[EtymEdge]:
        yield _EDGE
        msg = "normalize died"
        raise RuntimeError(msg)

    with pytest.raises(RuntimeError, match="normalize died"):
        write_edges(tmp_path / "edges.jsonl", _items())
    assert list(tmp_path.iterdir()) == []


def test_a_relation_line_names_each_word_once(tmp_path: Path) -> None:
    """A relation line holds no term-level fields, so the file stays small."""
    path = tmp_path / "edges.jsonl"
    write_edges(path, [_RELATION])
    assert path.read_bytes().count(b"big") == 1
    assert b"senses" not in path.read_bytes()
