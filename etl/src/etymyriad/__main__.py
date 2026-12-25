"""Command-line entry point for `etymyriad`; `--help` lists commands."""

import argparse
import logging
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

from etymyriad import datafiles
from etymyriad.config import (
    DEFAULT_CROSSCHECK_LIMIT,
    HTTP_TIMEOUT_SECONDS,
    USER_AGENT,
    Config,
    redact_dsn,
    redact_secrets,
)
from etymyriad.crosscheck import (
    check_trees,
    graph_index,
    sample_headwords,
    tree_headwords,
)
from etymyriad.dump import (
    ensure_filtered_dump,
    ensure_raw_dump,
    filter_dump,
    stream_entries,
)
from etymyriad.edgefile import read_edges, write_edges
from etymyriad.languages import SNAPSHOT_PATH, sync_snapshot
from etymyriad.load import load_edges
from etymyriad.model import EtymEdge
from etymyriad.normalize import field_paths, normalize

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator

    from etymyriad.model import GraphItem, RelType


_log = logging.getLogger(__name__)

_NO_EDGE_FILE = (
    "no edge file in data/: run `etymyriad normalize`, or pass --edges"
)
_LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"
_LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def _fmt(count: int) -> str:
    """Format a count with thousands separators for CLI/log output.

    Returns:
        `count` formatted with thousands separators, e.g. "10,287,531".
    """
    return f"{count:,}"


def _usage_error(message: str) -> int:
    print(message, file=sys.stderr)
    return 2


def _missing_fields_error(dump: Path) -> str | None:
    return datafiles.missing_fields_error(dump, field_paths())


def _check_usage(args: argparse.Namespace) -> str | None:
    """Check that the dump a command reads exists and kept every field.

    Returns:
        A message saying what is missing and how to supply it, or None
        when the command can run.
    """
    if args.command == "filter":
        return _missing_fields_error(Path(args.input))
    needs_dump = {"parse", "normalize", "crosscheck"}
    if args.command in needs_dump and not datafiles.data_path().is_file():
        return "no filtered dump in data/: run `etymyriad filter`"
    if args.command in needs_dump - {"parse"}:
        return _missing_fields_error(datafiles.data_path())
    return None


def _edges_to_read(args: argparse.Namespace) -> Path | None:
    return args.edges or datafiles.current_edge_file()


def _edges_to_write(args: argparse.Namespace) -> Path:
    return args.edges or datafiles.edges_path()


def _cited_dump_date() -> str:
    dump_date = datafiles.cited_dump_date()
    _log.info("citing the enwiktionary dump dated %s", dump_date)
    return dump_date


def _tally_rel_types(
    edges: Iterable[GraphItem], counts: Counter[RelType]
) -> Iterator[GraphItem]:
    for item in edges:
        if isinstance(item, EtymEdge):
            counts[item.rel_type] += 1
        yield item


def _print_rel_type_breakdown(counts: Counter[RelType]) -> None:
    for rel_type, count in counts.most_common():
        print(f"  {rel_type}: {_fmt(count)}")


def _load_and_report(config: Config, edges: Path, dump_date: str) -> None:
    _log.info("loading into %s", redact_dsn(config.database_url))
    counts: Counter[RelType] = Counter()
    loaded = load_edges(
        config.database_url,
        _tally_rel_types(read_edges(edges), counts),
        dump_date=dump_date,
    )
    print(f"loaded {_fmt(loaded)} edges from {_fmt(counts.total())} staged")
    _print_rel_type_breakdown(counts)


def _parse() -> int:
    count = sum(1 for _ in stream_entries(datafiles.data_path()))
    print(f"parsed {_fmt(count)} entries")
    return 0


def _fetch_dump() -> int:
    with httpx.Client(timeout=HTTP_TIMEOUT_SECONDS) as client:
        print(ensure_raw_dump(client))
    return 0


def _filter(args: argparse.Namespace) -> int:
    written = filter_dump(args.input)
    print(f"filtered {_fmt(written)} entries -> {datafiles.data_path()}")
    return 0


def _sync_languages(args: argparse.Namespace) -> int:
    with httpx.Client(
        headers={"User-Agent": USER_AGENT},
        timeout=HTTP_TIMEOUT_SECONDS,
    ) as client:
        snapshot = sync_snapshot(Path(args.output), client)
    print(
        f"synced {_fmt(len(snapshot['languages']))} languages, "
        f"{_fmt(len(snapshot['families']))} families, "
        f"{_fmt(len(snapshot['varieties']))} varieties -> {args.output}"
    )
    return 0


def _normalize(args: argparse.Namespace) -> int:
    edges = _edges_to_write(args)
    counts: Counter[RelType] = Counter()
    normalized = normalize(stream_entries(datafiles.data_path()))
    written = write_edges(edges, _tally_rel_types(normalized, counts))
    print(f"normalized {_fmt(written)} edges -> {edges}")
    _print_rel_type_breakdown(counts)
    return 0


def _load(args: argparse.Namespace, config: Config) -> int:
    edges = _edges_to_read(args)
    if edges is None:
        return _usage_error(_NO_EDGE_FILE)
    _load_and_report(config, edges, _cited_dump_date())
    return 0


def _crosscheck(args: argparse.Namespace) -> int:
    edges = _edges_to_read(args)
    if edges is None:
        return _usage_error(_NO_EDGE_FILE)
    dump_date = _cited_dump_date()
    index = graph_index(read_edges(edges))
    headwords, empty_lang_codes = sample_headwords(
        tree_headwords(stream_entries(datafiles.data_path())),
        args.lang or [],
        args.limit,
    )
    for lang_code in empty_lang_codes:
        print(f"{lang_code}: no trees in the dump")
    checked = edge_count = missing_count = 0
    with httpx.Client(timeout=HTTP_TIMEOUT_SECONDS) as client:
        for check in check_trees(client, headwords, index, dump_date):
            for edge, edited in check.misses:
                marker = " [page edited after dump]" if edited else ""
                print(
                    f"{check.headword} ({check.lang_code}): "
                    f"{edge.src_lang}:{edge.src_term} -> "
                    f"{edge.dst_lang}:{edge.dst_term} ({edge.keyword})"
                    f"{marker}"
                )
            checked += 1
            edge_count += check.edge_count
            missing_count += len(check.misses)
    print(
        f"checked {_fmt(checked)} trees: {_fmt(edge_count)} edges, "
        f"{_fmt(missing_count)} missing"
    )
    return 0


def _run_all(args: argparse.Namespace, config: Config) -> int:
    """Run `all`: fetch and filter the dump, normalize it, and load it.

    Returns:
        A process exit code (0 on success).
    """
    edges = _edges_to_write(args)
    with httpx.Client(timeout=HTTP_TIMEOUT_SECONDS) as client:
        dump = ensure_filtered_dump(client)
    dump_date = _cited_dump_date()
    fields_error = _missing_fields_error(dump)
    if fields_error is not None:
        return _usage_error(fields_error)
    if not args.force_normalize and datafiles.is_current(edges, dump):
        _log.info("reusing edge file %s (skip normalize)", edges)
    else:
        _log.info("normalizing dump -> %s", edges)
        written = write_edges(edges, normalize(stream_entries(dump)))
        _log.info("normalized %s edges -> %s", _fmt(written), edges)
    _load_and_report(config, edges, dump_date)
    return 0


def _dispatch(args: argparse.Namespace, config: Config) -> int:
    commands: dict[str, Callable[[], int]] = {
        "parse": _parse,
        "fetch-dump": _fetch_dump,
        "filter": lambda: _filter(args),
        "sync-languages": lambda: _sync_languages(args),
        "normalize": lambda: _normalize(args),
        "load": lambda: _load(args, config),
        "crosscheck": lambda: _crosscheck(args),
        "all": lambda: _run_all(args, config),
    }
    return commands[args.command]()


def _run(args: argparse.Namespace) -> int:
    """Run the parsed command.

    Returns:
        A process exit code (0 on success).
    """
    config = Config.from_env()
    usage_error = _check_usage(args)
    if usage_error is not None:
        return _usage_error(usage_error)
    try:
        return _dispatch(args, config)
    except Exception as e:  # ruff: ignore[blind-except] - last-resort DSN-safe guard
        _log.error("fatal: %s", redact_secrets(config.database_url, str(e)))
        return 1


def _open_log_file(path: Path) -> logging.FileHandler:
    """Open the log file, creating its directory.

    Returns:
        A handler that writes the shared log format to `path`.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, _LOG_DATE_FORMAT))
    return handler


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="etymyriad")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Log at DEBUG level instead of INFO.",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        help="Write the log here instead of data/logs/<command>-<time>.log.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("parse", help="Inspect the dump: count entries.")
    subparsers.add_parser(
        "fetch-dump",
        help="Download the raw dump kaikki.org serves, unless it is local.",
    )
    filter_parser = subparsers.add_parser(
        "filter",
        help="Keep registry languages and parser fields of a combined dump.",
    )
    filter_parser.add_argument(
        "--input",
        required=True,
        help="Combined dump path (.jsonl, .gz, or .zst).",
    )
    sync_languages = subparsers.add_parser(
        "sync-languages",
        help="Refresh the language registry snapshot from Wiktionary.",
    )
    sync_languages.add_argument(
        "--output",
        default=str(SNAPSHOT_PATH),
        help=f"Snapshot output path (default: {SNAPSHOT_PATH}).",
    )
    normalize_parser = subparsers.add_parser(
        "normalize", help="Parse and normalize the dump into an edge file."
    )
    normalize_parser.add_argument(
        "--edges",
        type=Path,
        help=(
            "Edge JSONL output path (default: data/etymyriad-edges.jsonl.zst)."
        ),
    )
    load_parser = subparsers.add_parser(
        "load", help="Load an edge file into Postgres."
    )
    crosscheck = subparsers.add_parser(
        "crosscheck",
        help="Diff the edge file against Wiktionary's etymology trees.",
    )
    crosscheck.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_CROSSCHECK_LIMIT,
        help=(
            "Trees to fetch, per language with --lang, one request per "
            f"second (default: {DEFAULT_CROSSCHECK_LIMIT})."
        ),
    )
    crosscheck.add_argument(
        "--lang",
        action="append",
        metavar="CODE",
        help="Sample only this language's trees; repeat for more.",
    )
    all_parser = subparsers.add_parser(
        "all", help="Parse, normalize, and load in one pass."
    )
    all_parser.add_argument(
        "--edges",
        type=Path,
        help=(
            "Edge JSONL path, reused if it is newer than the dump "
            "(default: data/etymyriad-edges.jsonl.zst)."
        ),
    )
    for edge_reader in (load_parser, crosscheck):
        edge_reader.add_argument(
            "--edges",
            type=Path,
            help=(
                "Edge JSONL input path "
                "(default: data/etymyriad-edges.jsonl.zst)."
            ),
        )
    all_parser.add_argument(
        "--force-normalize",
        action="store_true",
        help="Re-parse the dump even if the edge file exists.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the ETL.

    Args:
        argv: Command-line arguments, or None to read from the process args.

    Returns:
        A process exit code (0 on success).
    """
    args = _build_parser().parse_args(argv)
    level = logging.DEBUG if args.debug else logging.INFO
    logging.basicConfig(
        level=level, format=_LOG_FORMAT, datefmt=_LOG_DATE_FORMAT
    )
    root_logger = logging.getLogger()
    log_path = args.log_file or datafiles.default_log_path(
        args.command, datetime.now().astimezone()
    )
    try:
        file_handler = _open_log_file(log_path)
    except OSError as error:
        print(f"cannot open log file {log_path}: {error}", file=sys.stderr)
        return 2
    print(f"logging to {log_path}", file=sys.stderr)
    root_logger.addHandler(file_handler)
    try:
        return _run(args)
    finally:
        root_logger.removeHandler(file_handler)
        file_handler.close()


if __name__ == "__main__":
    sys.exit(main())  # pragma: no cover
