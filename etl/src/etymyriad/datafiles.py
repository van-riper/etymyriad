"""Where the ETL keeps its files on disk, and how it writes them safely."""

import contextlib
import json
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, Set
    from datetime import datetime

DATA_DIR = Path(__file__).resolve().parents[3] / "data"


def data_path() -> Path:
    """Locate the filtered dump.

    Returns:
        Its path in `DATA_DIR`, whether or not it exists.
    """
    return DATA_DIR / "etymyriad-data.jsonl.zst"


def default_log_path(command: str, started_at: datetime) -> Path:
    """Locate the log file of one run.

    Args:
        command: The subcommand the run executes.
        started_at: When the run began.

    Returns:
        A path in `DATA_DIR/logs` that names the command and start time.
    """
    return DATA_DIR / "logs" / f"{command}-{started_at:%Y-%m-%d-%H%M%S}.log"


def raw_dump_path(dump_date: str) -> Path:
    """Locate the raw dump for one dump date.

    Args:
        dump_date: The enwiktionary dump's date, as YYYY-MM-DD.

    Returns:
        Its path in `DATA_DIR`, whether or not it exists.
    """
    return DATA_DIR / f"wiktextract-data-{dump_date}.jsonl.gz"


def local_dump_date() -> str | None:
    """Find the date of the newest raw dump in the data directory.

    Returns:
        The date, as YYYY-MM-DD, or None when no raw dump is on disk.
    """
    dates = [
        path.name.removeprefix("wiktextract-data-").removesuffix(".jsonl.gz")
        for path in DATA_DIR.glob("wiktextract-data-*.jsonl.gz")
    ]
    return max(dates, default=None)


def cited_dump_date() -> str:
    """Read the dump date that citations and tree fetches name.

    The raw dump's file name carries it, so a load cites the dump it
    was built from even if kaikki.org has published a newer one since.

    Returns:
        The date, as YYYY-MM-DD.

    Raises:
        ValueError: If no raw dump is on disk.
    """
    dump_date = local_dump_date()
    if dump_date is None:
        msg = "no raw dump in data/: run `etymyriad fetch-dump`"
        raise ValueError(msg)
    return dump_date


def edges_path() -> Path:
    """Locate the edge file.

    Returns:
        Its path in `DATA_DIR`, whether or not it exists.
    """
    return DATA_DIR / "etymyriad-edges.jsonl.zst"


def is_current(edges: Path, dump: Path) -> bool:
    """Tell whether an edge file was written after its dump.

    Returns:
        True when the edge file exists and is no older than the dump.
    """
    try:
        return edges.stat().st_mtime >= dump.stat().st_mtime
    except FileNotFoundError:
        return False


def current_edge_file() -> Path | None:
    """Find the default edge file, if it is no older than either dump.

    A load must never pair one dump's edges with another's date, so an
    edge file older than the filtered or the raw dump on disk is stale.

    Returns:
        The edge file's path, or None when it is absent or stale.
    """
    edges = edges_path()
    if not edges.is_file():
        return None
    dumps = [data_path()]
    raw_date = local_dump_date()
    if raw_date is not None:
        dumps.append(raw_dump_path(raw_date))
    if all(is_current(edges, dump) for dump in dumps if dump.is_file()):
        return edges
    return None


@contextlib.contextmanager
def staged_path(path: Path) -> Generator[Path]:
    """Yield a sibling temp path that replaces `path` once the block ends.

    Readers pick files by name, so a crashed or interrupted write must
    never leave a partial file under a real one. A block that raises
    deletes the temp file instead.

    Args:
        path: The file the block's output should end up at.

    Yields:
        The temp path to write to.
    """
    staged = path.with_name(f"{path.name}.tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        yield staged
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def fields_path(data_file: Path) -> Path:
    """Locate the sidecar listing the fields a filtered dump kept.

    Returns:
        The `.fields.json` path beside the dump.
    """
    stem = data_file.name.removesuffix(".zst").removesuffix(".jsonl")
    return data_file.with_name(f"{stem}.fields.json")


def write_fields(data_file: Path, paths: Iterable[str]) -> None:
    """Record the field paths a filtered dump kept, beside it.

    Args:
        data_file: The filtered dump the paths describe.
        paths: Dotted field paths, as `normalize.field_paths` gives them.
    """
    with staged_path(fields_path(data_file)) as staged:
        text = json.dumps(sorted(paths), indent=2)
        staged.write_text(f"{text}\n", encoding="utf-8")


def read_fields(data_file: Path) -> frozenset[str] | None:
    """Read the field paths a filtered dump kept.

    Returns:
        The paths, or None when the dump has no sidecar.
    """
    try:
        text = fields_path(data_file).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    return frozenset(json.loads(text))


_REFILTER = "re-run `etymyriad filter` on the raw dump"


def missing_fields_error(dump: Path, required: Set[str]) -> str | None:
    """Explain why a dump lacks fields the parser reads, if it does.

    A dump with a sidecar, or at the default path, was trimmed by `filter`.
    Any other dump, such as the raw `.gz`, carries every field. A dump
    that doesn't exist is left for its reader to report.

    Args:
        dump: The dump a command is about to read.
        required: The dotted field paths the parser reads.

    Returns:
        An error message, or None when the dump is safe to read.
    """
    if not dump.exists():
        return None
    kept = read_fields(dump)
    if kept is None:
        if dump.resolve() != data_path().resolve():
            return None
        return f"{dump} has no {fields_path(dump).name}: {_REFILTER}"
    missing = ", ".join(sorted(required - kept))
    if not missing:
        return None
    return f"{dump} lacks fields the parser reads ({missing}): {_REFILTER}"
