"""Tests for the loop that diffs fetched trees against the graph."""

import httpx
import pytest

from etymyriad.crosscheck import (
    Miss,
    TreeCheck,
    TreeEdge,
    check_trees,
    graph_index,
)
from etymyriad.model import EtymEdge, RelType, Term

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
                                {"lang": "ang", "term": "wīn", "children": []}
                            ],
                        }
                    ],
                }
            ],
        }
    ],
}
_WYN_WINE = TreeEdge("enm", "wyn", "en", "wine", "inherited")
_WIN_WYN = TreeEdge("ang", "wīn", "enm", "wyn", "inherited")


@pytest.fixture
def fetches(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, str]]:
    """Serve the wine tree for wine and no tree for anything else.

    Returns:
        A list that gains the (headword, language, date) of each fetch.
    """
    fetched: list[tuple[str, str, str]] = []

    def _fake_fetch(
        _client: object, headword: str, lang_code: str, dump_date: str
    ) -> object:
        fetched.append((headword, lang_code, dump_date))
        return _WINE_TREE if headword == "wine" else None

    monkeypatch.setattr("etymyriad.crosscheck.check.fetch_tree", _fake_fetch)
    return fetched


@pytest.fixture
def sleeps_seconds(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record the pauses between fetches instead of taking them.

    Returns:
        A list that gains the length of each pause.
    """
    slept: list[float] = []
    monkeypatch.setattr("etymyriad.crosscheck.check.time.sleep", slept.append)
    return slept


@pytest.fixture
def checked_pages(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Report every page as edited after the dump.

    Returns:
        A list that gains the (language, term) of each page checked.
    """
    checked: list[tuple[str, str]] = []

    def _fake_edited(
        _client: object, lang_code: str, term: str, _dump_date: str
    ) -> bool:
        checked.append((lang_code, term))
        return True

    monkeypatch.setattr(
        "etymyriad.crosscheck.check.edited_after_dump", _fake_edited
    )
    return checked


def test_check_trees_reports_the_edges_the_graph_lacks(
    fetches: list[tuple[str, str, str]],
    sleeps_seconds: list[float],
    checked_pages: list[tuple[str, str]],
) -> None:
    """Only ancestor pages render as of today, so only they get checked."""
    index = graph_index([
        EtymEdge(
            src=Term("ang", "wīn"),
            dst=Term("enm", "wyn"),
            rel_type=RelType.INHERITED,
            anchor="a",
        )
    ])

    with httpx.Client() as client:
        checks = list(
            check_trees(
                client, [("water", "en"), ("wine", "en")], index, "2026-09-02"
            )
        )

    assert checks == [
        TreeCheck(
            "wine",
            "en",
            edge_count=2,
            misses=[Miss(_WYN_WINE, edited_after_dump=False)],
        )
    ]
    assert fetches == [
        ("water", "en", "2026-09-02"),
        ("wine", "en", "2026-09-02"),
    ]
    assert checked_pages == []
    assert sleeps_seconds == [1]


@pytest.mark.usefixtures("fetches", "sleeps_seconds")
def test_check_trees_marks_ancestor_pages_edited_after_the_dump(
    checked_pages: list[tuple[str, str]],
) -> None:
    """The focus page renders at the dump, so only ancestors get marked."""
    with httpx.Client() as client:
        (check,) = check_trees(client, [("wine", "en")], {}, "2026-09-02")

    assert check.misses == [
        Miss(_WIN_WYN, edited_after_dump=True),
        Miss(_WYN_WINE, edited_after_dump=False),
    ]
    assert checked_pages == [("enm", "wyn")]
