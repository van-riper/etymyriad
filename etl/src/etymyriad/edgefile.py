"""Serialize etymology edges to and from the JSONL intermediate.

The `normalize` step writes edges here, plus a lone term for any entry
that produced none and each numbered section's claims, so the `load`
step can read them back without
re-parsing the dump. One JSON object per line keeps the file streamable.
"""

import logging
import time
from compression import zstd
from pathlib import Path
from typing import TYPE_CHECKING

import msgspec

from etymyriad.config import PROGRESS_LOG_INTERVAL, ZSTD_LEVEL
from etymyriad.datafiles import staged_path
from etymyriad.model import EtymEdge, SectionClaim, SemanticRelation, Term

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from etymyriad.model import GraphItem

_log = logging.getLogger(__name__)
_ENCODER = msgspec.json.Encoder()
_DECODER = msgspec.json.Decoder()


def item_to_json(item: GraphItem) -> bytes:
    """Serialize one graph item to one JSON line.

    Args:
        item: The edge, relation, lone term, or section claim.

    Returns:
        One line of compact UTF-8 JSON, without its newline.
    """
    return _ENCODER.encode(item)


def _item_from_json(line: bytes) -> GraphItem:
    """Reconstruct an edge, relation, lone term, or claim from a JSON line.

    Only an edge's JSON object has a "rel_type" key, only a relation's
    has a "kind" key, and only a claim's has a "listed" key, so those
    keys tell the four apart without a separate discriminator field.

    Args:
        line: A JSON object `write_edges` wrote.

    Returns:
        The reconstructed item.
    """
    data = _DECODER.decode(line)
    if "rel_type" in data:
        return msgspec.convert(data, EtymEdge)
    if "kind" in data:
        return msgspec.convert(data, SemanticRelation)
    if "listed" in data:
        return msgspec.convert(data, SectionClaim)
    return msgspec.convert(data, Term)


def _log_progress(count: int, started_seconds: float) -> None:
    """Log the running line count and its rate since `started_seconds`."""
    items_per_second = count / (time.monotonic() - started_seconds)
    _log.info(
        "wrote %s edges (%s/sec)",
        f"{count:,}",
        f"{items_per_second:,.0f}",
    )


def write_edges(
    path: str | Path,
    edges: Iterable[GraphItem],
    *,
    log_every: int = PROGRESS_LOG_INTERVAL,
) -> int:
    """Write edges to a JSONL file, one per line.

    A `.zst`-suffixed path is zstd-compressed. The file appears only once
    complete; a failed run leaves none.

    Args:
        path: Destination file path.
        edges: The etymology edges to write, plus the lone terms and
            section claims `normalize()` yielded.
        log_every: Emit an INFO progress log every this many edges, so a
            long normalize run stays visible in `tail -f` instead of going
            silent until it finishes. A final line logs the total when it
            is not a multiple of this.

    Returns:
        The number of lines written.
    """
    count = 0
    started_seconds = time.monotonic()
    path = Path(path)
    with (
        staged_path(path) as staged,
        (
            zstd.open(staged, "wb", level=ZSTD_LEVEL)
            if path.suffix == ".zst"
            else staged.open("wb")
        ) as handle,
    ):
        for item in edges:
            handle.write(item_to_json(item))
            handle.write(b"\n")
            count += 1
            if count % log_every == 0:
                _log_progress(count, started_seconds)
    if count % log_every:
        _log_progress(count, started_seconds)
    return count


def read_edges(path: str | Path) -> Iterator[GraphItem]:
    """Stream edges from a JSONL file written by `write_edges`.

    A `.zst`-suffixed path is decompressed.

    Args:
        path: Source file path.

    Yields:
        One item per non-empty line.
    """
    path = Path(path)
    opener = zstd.open if path.suffix == ".zst" else Path.open
    with opener(path, "rb") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped:
                yield _item_from_json(stripped)
