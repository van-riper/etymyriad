"""Tests for downloading, reading, and filtering the dump."""

import gzip
import itertools
import logging
from typing import TYPE_CHECKING

import httpx
import pytest

from etymyriad.config import USER_AGENT
from etymyriad.dump import (
    download_raw_dump,
    served_dump_date,
    stream_entries,
)

if TYPE_CHECKING:
    from pathlib import Path

_PAGE = (
    "<p>This data is based on structured data extracted on 2026-10-03 "
    "from the enwiktionary dump dated 2026-09-02 using "
    '<a href="https://github.com/tatuylonen/wiktextract">wiktextract</a>.'
    "</p>"
)


def _kaikki(
    page: str, status_code: int = 200
) -> tuple[httpx.Client, list[httpx.Request]]:
    """Fake kaikki.org's download page.

    Returns:
        The client, and the list each request it sends is appended to.
    """
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status_code, text=page)

    return httpx.Client(transport=httpx.MockTransport(handle)), requests


def test_reads_the_dump_date_not_the_extraction_date() -> None:
    """The page names two dates; citations need the enwiktionary one."""
    client, requests = _kaikki(_PAGE)

    assert served_dump_date(client) == "2026-09-02"

    (request,) = requests
    assert request.url == "https://kaikki.org/dictionary/rawdata.html"
    assert request.headers["User-Agent"] == USER_AGENT


def test_a_page_without_a_dump_date_raises() -> None:
    """A reworded page fails loudly instead of citing a wrong date."""
    client, _ = _kaikki("<p>Downloads are temporarily unavailable.</p>")

    with pytest.raises(ValueError, match="names no enwiktionary dump date"):
        served_dump_date(client)


def test_an_impossible_dump_date_raises() -> None:
    """A date Postgres would reject is caught before the load starts."""
    client, _ = _kaikki("from the enwiktionary dump dated 2026-13-01 using")

    with pytest.raises(ValueError, match="impossible dump date 2026-13-01"):
        served_dump_date(client)


def test_follows_a_redirect_to_the_page() -> None:
    """CI reads the page with `curl -L`, so a moved page must still work."""
    moved_to = "https://kaikki.org/dictionary/moved.html"

    def handle(request: httpx.Request) -> httpx.Response:
        if str(request.url) == moved_to:
            return httpx.Response(200, text=_PAGE)
        return httpx.Response(301, headers={"Location": moved_to})

    client = httpx.Client(transport=httpx.MockTransport(handle))

    assert served_dump_date(client) == "2026-09-02"


def test_download_raw_dump_writes_the_body_to_the_destination(
    tmp_path: Path,
) -> None:
    """The dump lands at the destination, fetched with our User-Agent."""
    client, requests = _kaikki("dump bytes")
    destination = tmp_path / "data" / "wiktextract-data-2026-09-02.jsonl.gz"

    download_raw_dump(client, destination)

    assert destination.read_text(encoding="utf-8") == "dump bytes"
    (request,) = requests
    assert str(request.url) == (
        "https://kaikki.org/dictionary/raw-wiktextract-data.jsonl.gz"
    )
    assert request.headers["User-Agent"] == USER_AGENT


def test_a_failed_download_leaves_no_file(tmp_path: Path) -> None:
    """A 5xx raises and leaves neither the dump nor a partial temp file."""
    client, _ = _kaikki("oops", status_code=503)
    destination = tmp_path / "wiktextract-data-2026-09-02.jsonl.gz"

    with pytest.raises(httpx.HTTPStatusError):
        download_raw_dump(client, destination)

    assert list(tmp_path.iterdir()) == []


def _timing_out_then_serving(
    timeouts: int, body: bytes
) -> tuple[httpx.Client, list[httpx.Request]]:
    """Fake a dump whose first requests time out mid-read.

    Returns:
        The client, and the list each request it sends is appended to.
    """
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) <= timeouts:
            msg = "stalled"
            raise httpx.ReadTimeout(msg, request=request)
        return httpx.Response(200, content=body)

    return httpx.Client(transport=httpx.MockTransport(handle)), requests


def test_a_read_timeout_is_retried(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A stalled stream restarts the download instead of failing the run."""
    client, requests = _timing_out_then_serving(1, b"dump bytes")
    destination = tmp_path / "dump.jsonl.gz"

    with caplog.at_level(logging.WARNING, logger="etymyriad.dump"):
        download_raw_dump(client, destination)

    assert destination.read_bytes() == b"dump bytes"
    assert len(requests) == 2
    assert [record.getMessage() for record in caplog.records] == [
        "download timed out (attempt 1 of 3); retrying"
    ]


def test_a_read_timeout_on_every_attempt_raises(tmp_path: Path) -> None:
    """Retries are bounded, and a final timeout leaves no file."""
    client, requests = _timing_out_then_serving(99, b"")

    with pytest.raises(httpx.ReadTimeout):
        download_raw_dump(client, tmp_path / "dump.jsonl.gz")

    assert len(requests) == 3
    assert list(tmp_path.iterdir()) == []


def _chunked_dump(
    chunks: list[bytes], content_length: int | None
) -> httpx.Client:
    """Fake a dump served in chunks, with or without a Content-Length.

    Returns:
        A client whose every request gets the chunked dump.
    """
    headers = {}
    if content_length is not None:
        headers["Content-Length"] = str(content_length)

    def handle(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers=headers, content=iter(chunks))

    return httpx.Client(transport=httpx.MockTransport(handle))


@pytest.fixture
def _progress_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Log every 10 seconds on a clock that moves 6 seconds per read."""
    monkeypatch.setattr("etymyriad.dump.DUMP_PROGRESS_INTERVAL_SECONDS", 10)
    readings = itertools.count(0, 6)
    monkeypatch.setattr("etymyriad.dump.monotonic", lambda: next(readings))


@pytest.mark.usefixtures("_progress_clock")
@pytest.mark.parametrize(
    ("chunks", "content_length", "expected"),
    [
        pytest.param(
            [b"aaaa", b"bbbb", b"cc", b"dd"],
            12,
            [
                "downloading the raw dump (12 B)",
                "downloaded 8 B of 12 B (66%)",
                "downloaded 12 B of 12 B (100%)",
                "downloaded the raw dump (12 B)",
            ],
            id="known-size",
        ),
        pytest.param(
            [b"aa", b"aa", b"bb"],
            None,
            [
                "downloading the raw dump (size unknown)",
                "downloaded 4 B",
                "downloaded the raw dump (6 B)",
            ],
            id="unknown-size",
        ),
        pytest.param(
            [b"aa", b"aa", b"bb"],
            5 * 1024**3 // 2,
            [
                "downloading the raw dump (2.50 GiB)",
                "downloaded 4 B of 2.50 GiB (0%)",
                "downloaded the raw dump (6 B)",
            ],
            id="gib-size",
        ),
    ],
)
def test_download_logs_progress(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    chunks: list[bytes],
    content_length: int | None,
    expected: list[str],
) -> None:
    """Each elapsed interval logs the bytes so far, and the percent if known."""
    client = _chunked_dump(chunks, content_length=content_length)

    with caplog.at_level(logging.INFO, logger="etymyriad.dump"):
        download_raw_dump(client, tmp_path / "dump.jsonl.gz")

    assert [record.getMessage() for record in caplog.records] == expected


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
