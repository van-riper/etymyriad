"""Download, read, and filter the Wiktextract dump.

kaikki.org keeps only its latest dump, at an undated URL, and states that
dump's date on its download page. Citations name the date, so the ETL
reads it from there. The dump is JSONL, one entry per line, so it is
streamed line by line and never held in memory.
"""

import gzip
import logging
import re
from collections import Counter
from compression import zstd
from datetime import date
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING

import httpx
import msgspec

from etymyriad import datafiles
from etymyriad.config import (
    DUMP_DOWNLOAD_ATTEMPTS,
    DUMP_PROGRESS_INTERVAL_SECONDS,
    KAIKKI_RAW_DUMP_URL,
    KAIKKI_RAWDATA_URL,
    UNMAPPED_LOG_LIMIT,
    USER_AGENT,
    ZSTD_LEVEL,
)
from etymyriad.languages import is_known_language
from etymyriad.normalize import WiktextractEntry, field_paths

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

_log = logging.getLogger(__name__)

_DUMP_DATE = re.compile(r"enwiktionary dump dated (\d{4}-\d{2}-\d{2})")


def served_dump_date(client: httpx.Client) -> str:
    """Read the date of the enwiktionary dump kaikki.org serves now.

    Args:
        client: The HTTP client to use.

    Returns:
        The dump's date, as YYYY-MM-DD.

    Raises:
        ValueError: If the page names no dump date, or one that doesn't
            exist.
    """
    response = client.get(
        KAIKKI_RAWDATA_URL,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    )
    response.raise_for_status()
    match = _DUMP_DATE.search(response.text)
    if match is None:
        msg = f"{KAIKKI_RAWDATA_URL} names no enwiktionary dump date"
        raise ValueError(msg)
    served = match.group(1)
    try:
        date.fromisoformat(served)
    except ValueError as e:
        msg = f"{KAIKKI_RAWDATA_URL} names an impossible dump date {served}"
        raise ValueError(msg) from e
    return served


def _format_size(size_bytes: int) -> str:
    """Format a byte count with the largest unit that keeps it above one.

    Args:
        size_bytes: The size to format.

    Returns:
        The size with its unit, such as "1.5 MiB".
    """
    size = float(size_bytes)
    for unit in ("B", "KiB", "MiB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.2f} GiB"


def _download_once(client: httpx.Client, destination: Path) -> None:
    """Stream the raw dump to `destination`.

    Args:
        client: The HTTP client to use.
        destination: Where to put the dump.
    """
    with (
        datafiles.staged_path(destination) as staged,
        client.stream(
            "GET",
            KAIKKI_RAW_DUMP_URL,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ) as response,
        staged.open("wb") as handle,
    ):
        response.raise_for_status()
        total_bytes = int(response.headers.get("Content-Length", 0))
        _log.info(
            "downloading the raw dump (%s)",
            _format_size(total_bytes) if total_bytes else "size unknown",
        )
        last_report_seconds = monotonic()
        for chunk in response.iter_bytes():
            handle.write(chunk)
            now_seconds = monotonic()
            if (
                now_seconds - last_report_seconds
                < DUMP_PROGRESS_INTERVAL_SECONDS
            ):
                continue
            last_report_seconds = now_seconds
            downloaded_bytes = response.num_bytes_downloaded
            if total_bytes:
                _log.info(
                    "downloaded %s of %s (%d%%)",
                    _format_size(downloaded_bytes),
                    _format_size(total_bytes),
                    downloaded_bytes * 100 // total_bytes,
                )
            else:
                _log.info("downloaded %s", _format_size(downloaded_bytes))
    _log.info(
        "downloaded the raw dump (%s)",
        _format_size(response.num_bytes_downloaded),
    )


def download_raw_dump(client: httpx.Client, destination: Path) -> None:
    """Download the raw enwiktionary dump kaikki.org serves now.

    The file appears at `destination` only once it is complete. A read
    timeout restarts the download, up to `DUMP_DOWNLOAD_ATTEMPTS` tries.

    Args:
        client: The HTTP client to use.
        destination: Where to put the dump.

    Raises:
        httpx.ReadTimeout: If every attempt timed out.
    """
    for attempt in range(1, DUMP_DOWNLOAD_ATTEMPTS + 1):
        try:
            _download_once(client, destination)
        except httpx.ReadTimeout:
            if attempt == DUMP_DOWNLOAD_ATTEMPTS:
                raise
            _log.warning(
                "download timed out (attempt %d of %d); retrying",
                attempt,
                DUMP_DOWNLOAD_ATTEMPTS,
            )
        else:
            return


def _is_redirect(line: str) -> bool:
    """Whether a line is a Wiktextract page redirect rather than an entry.

    A redirect looks like
    {"title": ..., "redirect": ..., "pos": "hard-redirect"}.

    Returns:
        True when the line decodes to an object with a "redirect" key.
    """
    record = msgspec.json.decode(line)
    return isinstance(record, dict) and "redirect" in record


def stream_entries(dump_path: str | Path) -> Iterator[WiktextractEntry]:
    """Stream decoded entries from a Wiktextract JSONL dump.

    Blank lines and page redirects are skipped. A line that isn't JSON,
    or an entry that names no word and language, is logged and skipped
    rather than aborting a run that can take over an hour against the
    full dump.
    Iteration is lazy, so the whole dump never lands in memory. A
    `.gz` or `.zst` path is transparently decompressed.

    Args:
        dump_path: Path to the JSONL Wiktextract dump.

    Yields:
        One entry per valid, non-empty line.

    Raises:
        FileNotFoundError: If the dump path does not exist.
    """
    path = Path(dump_path)
    openers = {".gz": gzip.open, ".zst": zstd.open}
    opener = openers.get(path.suffix, Path.open)
    try:
        handle = opener(path, mode="rt", encoding="utf-8")
    except FileNotFoundError as e:
        msg = f"Wiktextract dump not found: {path}"
        raise FileNotFoundError(msg) from e

    decoder = msgspec.json.Decoder(WiktextractEntry)
    with handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                yield decoder.decode(stripped)
            except msgspec.ValidationError as e:
                if _is_redirect(stripped):
                    continue
                _log.warning(
                    "skipping malformed entry at line %d: %s", line_number, e
                )
            except msgspec.DecodeError:
                _log.warning("skipping malformed JSONL at line %d", line_number)


def _write_entries(path: Path, entries: Iterable[WiktextractEntry]) -> int:
    encoder = msgspec.json.Encoder()
    count = 0
    with zstd.open(path, "wb", level=ZSTD_LEVEL) as handle:
        for entry in entries:
            handle.write(encoder.encode(entry))
            handle.write(b"\n")
            count += 1
    return count


def filter_dump(source: str | Path) -> int:
    """Write the filtered dump from a combined dump.

    Keeps the entries whose language the registry knows, trimmed to the
    fields the parser reads, and logs how many each unknown code lost.

    Args:
        source: Combined dump path (.jsonl, .gz, or .zst).

    Returns:
        How many entries were kept.
    """
    output = datafiles.data_path()
    dropped: Counter[str] = Counter()

    def kept(entry: WiktextractEntry) -> bool:
        if is_known_language(entry.lang_code):
            return True
        dropped[entry.lang_code] += 1
        return False

    entries = filter(kept, stream_entries(source))
    with datafiles.staged_path(output) as staged:
        written = _write_entries(staged, entries)
        datafiles.write_fields(output, field_paths())
    if dropped:
        _log.warning(
            "dropped %s entries with unknown language codes: %s",
            f"{dropped.total():,}",
            ", ".join(
                f"{code}: {count}"
                for code, count in dropped.most_common(UNMAPPED_LOG_LIMIT)
            ),
        )
    return written


def ensure_raw_dump(client: httpx.Client) -> Path:
    """Download the served raw dump unless one at least as new is on disk.

    Args:
        client: The HTTP client to use.

    Returns:
        The newest raw dump's path.

    Raises:
        ValueError: If kaikki.org began serving another dump during the
            download, so the file would be named for the wrong date.
    """
    _log.info("reading the dump date off kaikki.org")
    dump_date = served_dump_date(client)
    local_date = datafiles.local_dump_date()
    if local_date is not None and local_date >= dump_date:
        return datafiles.raw_dump_path(local_date)
    raw = datafiles.raw_dump_path(dump_date)
    _log.info("downloading the dump dated %s -> %s", dump_date, raw)
    download_raw_dump(client, raw)
    served_after = served_dump_date(client)
    if served_after != dump_date:
        raw.unlink()
        msg = (
            f"kaikki.org moved from {dump_date} to {served_after} mid-download"
        )
        raise ValueError(msg)
    return raw


def ensure_filtered_dump(client: httpx.Client) -> Path:
    """Bring the filtered dump up to date with what kaikki.org serves.

    Downloads the raw dump if needed, then filters it unless the
    filtered dump already postdates it.

    Args:
        client: The HTTP client to use.

    Returns:
        The filtered dump's path.
    """
    raw = ensure_raw_dump(client)
    dump = datafiles.data_path()
    if not datafiles.is_current(dump, raw):
        _log.info("filtering %s -> %s", raw, dump)
        written = filter_dump(raw)
        _log.info("filtered %s entries", f"{written:,}")
    return dump
