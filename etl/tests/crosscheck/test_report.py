"""Tests for choosing which dump entries carry an etymology tree."""

import msgspec
import pytest

from etymyriad.crosscheck import (
    headwords_by_language,
    sample_headwords,
    tree_headwords,
)
from etymyriad.normalize import WiktextractEntry


def _entry(
    word: str, lang_code: str, *calls: dict[str, str]
) -> WiktextractEntry:
    return msgspec.convert(
        {
            "word": word,
            "lang_code": lang_code,
            "etymology_templates": [
                {"name": "etymon", "args": args} for args in calls
            ],
        },
        WiktextractEntry,
    )


def test_entry_with_a_tree_flag_is_selected() -> None:
    """`tree=1` on an etymon call marks an entry that has a tree."""
    entries = [_entry("wine", "en", {"1": "en", "2": ":inh", "tree": "1"})]
    assert list(tree_headwords(entries)) == [("wine", "en")]


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            {"name": "etymon", "args": {"1": "en", "2": ":inh"}},
            id="etymon-without-tree",
        ),
        pytest.param(
            {"name": "inh", "args": {"tree": "1"}}, id="inh-with-tree-arg"
        ),
    ],
)
def test_call_without_a_tree_is_skipped(call: dict[str, object]) -> None:
    """Only an etymon call with `tree` renders a tree."""
    entry = {"word": "x", "lang_code": "en", "etymology_templates": [call]}
    entries = [msgspec.convert(entry, WiktextractEntry)]
    assert list(tree_headwords(entries)) == []


def test_headword_with_several_entries_is_yielded_once() -> None:
    """Entries share one page, so a headword needs one fetch."""
    call = {"1": "en", "2": ":inh", "tree": "1"}
    entries = [_entry("free", "en", call), _entry("free", "en", call)]
    assert list(tree_headwords(entries)) == [("free", "en")]


@pytest.mark.parametrize(
    ("headwords", "lang_codes", "limit", "expected"),
    [
        pytest.param(
            [
                ("cat", "en"),
                ("kitab", "ar"),
                ("dog", "en"),
                ("qalam", "ar"),
                ("bab", "ar"),
            ],
            ["ar", "en"],
            2,
            {"ar": ["kitab", "qalam"], "en": ["cat", "dog"]},
            id="limit-per-language",
        ),
        pytest.param(
            [("kitab", "ar"), ("qalam", "ar"), ("cat", "en")],
            ["ar", "en"],
            1,
            {"ar": ["kitab"], "en": ["cat"]},
            id="full-language-skips-its-next-word",
        ),
        pytest.param(
            [("cat", "en"), ("kitab", "ar")],
            ["ar"],
            5,
            {"ar": ["kitab"]},
            id="unchosen-language",
        ),
        pytest.param(
            [("cat", "en")], ["zh"], 5, {"zh": []}, id="language-with-no-trees"
        ),
    ],
)
def test_sample_per_language(
    headwords: list[tuple[str, str]],
    lang_codes: list[str],
    limit: int,
    expected: dict[str, list[str]],
) -> None:
    """Each chosen language gets its own quota, in dump order."""
    assert headwords_by_language(headwords, lang_codes, limit) == expected


def test_sample_stops_reading_once_every_quota_is_full() -> None:
    """The dump is long, so reading ends when no language needs more."""
    headwords = iter([("cat", "en"), ("dog", "en"), ("fox", "en")])
    headwords_by_language(headwords, ["en"], 1)
    assert next(headwords) == ("dog", "en")


@pytest.mark.parametrize(
    ("lang_codes", "expected_sample", "expected_empty"),
    [
        pytest.param(
            [], [("cat", "en"), ("kitab", "ar")], [], id="any-language"
        ),
        pytest.param(
            ["ar", "zh", "en"],
            [("kitab", "ar"), ("qalam", "ar"), ("cat", "en")],
            ["zh"],
            id="chosen-languages",
        ),
    ],
)
def test_sample_headwords_takes_the_limit_overall_or_per_language(
    lang_codes: list[str],
    expected_sample: list[tuple[str, str]],
    expected_empty: list[str],
) -> None:
    """Without languages the limit is overall, else it is per language."""
    headwords = [("cat", "en"), ("kitab", "ar"), ("qalam", "ar")]
    assert sample_headwords(headwords, lang_codes, 2) == (
        expected_sample,
        expected_empty,
    )
