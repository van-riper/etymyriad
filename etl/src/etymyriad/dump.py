"""Download, read, and filter the Wiktextract dump.

kaikki.org keeps only its latest dump, at an undated URL, and states that
dump's date on its download page. Citations name the date, so the ETL
reads it from there. The dump is JSONL, one entry per line, so it is
streamed line by line and never held in memory.
"""

import gzip
import logging
import re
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
    USER_AGENT,
)
from etymyriad.normalize import WiktextractEntry

if TYPE_CHECKING:
    from collections.abc import Iterator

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


def stream_entries(dump_path: str | Path) -> Iterator[WiktextractEntry]:
    """Stream decoded entries from a Wiktextract JSONL dump.

    Blank lines and page redirects are skipped. A line that isn't JSON,
    or an entry that names no word and language, is logged and skipped
    rather than aborting a run that can take over an hour against the
    full dump.
    Iteration is lazy, so the whole dump never lands in memory. A
    `.gz`-suffixed path is transparently decompressed.

    Args:
        dump_path: Path to the JSONL Wiktextract dump.

    Yields:
        One entry per valid, non-empty line.

    Raises:
        FileNotFoundError: If the dump path does not exist.
    """
    path = Path(dump_path)
    opener = gzip.open if path.suffix == ".gz" else Path.open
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


def _is_redirect(line: str) -> bool:
    """Whether a line is a Wiktextract page redirect rather than an entry.

    A redirect looks like
    {"title": ..., "redirect": ..., "pos": "hard-redirect"}.

    Returns:
        True when the line decodes to an object with a "redirect" key.
    """
    record = msgspec.json.decode(line)
    return isinstance(record, dict) and "redirect" in record
