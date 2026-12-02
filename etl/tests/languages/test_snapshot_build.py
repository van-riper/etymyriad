"""Tests for joining Wiktionary exports with Wikidata ISO codes."""

from typing import TYPE_CHECKING

import pytest

from etymyriad.languages._snapshot import (
    WikidataIso,
    WiktionaryExports,
    build_snapshot,
    strip_modules,
)

if TYPE_CHECKING:
    from etymyriad.languages._snapshot import Snapshot

_WIKTIONARY = WiktionaryExports(
    languages={
        "en": {
            "1": "English",
            "2": 1860,
            "3": "gmw",
            "4": "Latn,Brai",
            "type": "regular",
            "wikimedia_codes": "en,simple",
        },
        "fr": {"1": "French", "2": 150, "3": "roa", "type": "regular"},
        "sh": {"1": "Serbo-Croatian", "2": 9301, "type": "regular"},
        "bh": {"1": "Bihari", "2": 135305, "type": "regular"},
        "pra": {"1": "Prakrit", "2": 192170, "type": "regular"},
        "ang": {"1": "Old English", "2": 42365, "type": "regular"},
        "mkh-mvi": {"1": "Middle Vietnamese", "2": 9199, "type": "regular"},
        "gmw-pro": {"1": "Proto-West Germanic", "type": "reconstructed"},
        "ru": {
            "1": "Russian",
            "type": "regular",
            "strip_diacritics": {
                "Cyrl": {
                    "remove_diacritics": "\u0300\u0301\u0308",
                    "remove_exceptions": {"1": "Ё", "2": "ё"},
                    "from": {"1": "\u2019"},
                    "to": {"1": "'"},
                },
            },
        },
        "be": {
            "1": "Belarusian",
            "type": "regular",
            "strip_diacritics": {
                "Cyrl": {"remove_diacritics": "\u0300\u0301"},
                "Latn": {
                    "remove_diacritics": "\u0301\u0306",
                    "remove_exceptions": {"1": "ć"},
                },
            },
        },
        "bg": {
            "1": "Bulgarian",
            "type": "regular",
            "strip_diacritics": {
                "remove_diacritics": "\u0300\u0301",
                "remove_exceptions": {"1": "%f[^%z%s]ѝ%f[%z%s]"},
            },
        },
        "mk": {
            "1": "Macedonian",
            "type": "regular",
            "strip_diacritics": {
                "remove_diacritics": "\u0301",
                "remove_exceptions": ["Ѓ", "ѓ"],
            },
        },
        "lt": {
            "1": "Lithuanian",
            "4": "Latn",
            "type": "regular",
            "strip_diacritics": "lt-common",
        },
        "ar": {
            "1": "Arabic",
            "4": "Arab",
            "type": "regular",
            "strip_diacritics": {"Arab": "ar-stripdiacritics"},
        },
        "he": {"1": "Hebrew", "4": "Hebr", "type": "regular"},
        "am": {"1": "Amharic", "4": "Ethi", "type": "regular"},
        "aa": {"1": "Afar", "4": "Latn,Ethi", "type": "regular"},
        "xga": {"1": "Galatian", "4": "Latn,Polyt", "type": "regular"},
        "syc": {
            "1": "Classical Syriac",
            "type": "regular",
            "strip_diacritics": {"remove_diacritics": "\u0331\u0730-\u0733"},
        },
    },
    families={
        "gmw": {"1": "West Germanic", "2": 26721},
        "gmw-ang": {"1": "Anglic", "3": "gmw", "protoLanguage": "ang"},
        "cel-bry": {"1": "Brythonic"},
    },
    varieties={"la-lat": {"1": "Late Latin", "2": 1503113, "parent": "la"}},
    scripts={
        "Latn": {},
        "Brai": {},
        "Arab": {},
        "Hebr": {"strip_diacritics": "Hebr-common"},
        "Ethi": {"strip_diacritics": {"remove_diacritics": "\u135d\u135e"}},
        "Polyt": {"strip_diacritics": "Polyt-stripdiacritics"},
    },
)
_MODULE_MARKS = {"lt": "\u0300\u0301\u0303", "he": "\u05b0\u05b8"}

_WIKIDATA = WikidataIso(
    iso639_3_by_item={
        1860: frozenset({"eng"}),
        150: frozenset({"fra"}),
        9301: frozenset({"hbs"}),
        42365: frozenset({"ang"}),
        9199: frozenset({"vie"}),
    },
    iso639_1_by_item={
        1860: frozenset({"en"}),
        150: frozenset({"fr"}),
        9301: frozenset({"sh"}),
        135305: frozenset({"bh"}),
    },
    iso639_2_by_item={150: frozenset({"fra", "fre"})},
    iso639_5_codes=frozenset({"gmw"}),
)


def _build() -> Snapshot:
    return build_snapshot(
        _WIKTIONARY, _WIKIDATA, {"wikidata": "CC0"}, _MODULE_MARKS
    )


def _fields(code: str, prefix: str) -> dict[str, object]:
    language = _build()["languages"][code]
    return {
        field: value
        for field, value in language.items()
        if field.startswith(prefix)
    }


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        pytest.param("en", {"iso639_1": "en", "iso639_3": "eng"}, id="en"),
        pytest.param(
            "sh", {"iso639_1": "sh", "iso639_3": "hbs"}, id="sh-deprecated"
        ),
        pytest.param("bh", {"iso639_1": "bh"}, id="bh-no-iso639-3"),
        pytest.param(
            "fr",
            {"iso639_1": "fr", "iso639_3": "fra", "iso639_2b": "fre"},
            id="fr-bibliographic",
        ),
        pytest.param("ang", {"iso639_3": "ang"}, id="ang-confirmed"),
        pytest.param("pra", {}, id="pra-collective"),
        pytest.param("mkh-mvi", {}, id="mkh-mvi-never-borrows-vie"),
    ],
)
def test_iso_codes_join_through_wikidata(
    code: str, expected: dict[str, str]
) -> None:
    """ISO codes come from the item Wikidata confirms, never its QID."""
    assert _fields(code, "iso639") == expected


def test_language_fields_are_unpacked() -> None:
    """Positional export fields become named, typed snapshot fields."""
    english = _build()["languages"]["en"]
    assert english["name"] == "English"
    assert english.get("family") == "gmw"
    assert english.get("wikidata_qid") == 1860
    assert english.get("scripts") == ["Latn", "Brai"]
    assert english.get("wikimedia_codes") == ["en", "simple"]


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        pytest.param(
            "ru",
            {
                "strip_marks": "\u0300\u0301\u0308",
                "strip_exceptions": ["Ё", "ё"],
            },
            id="ru",
        ),
        pytest.param(
            "be",
            {"strip_marks": "\u0300\u0301\u0306", "strip_exceptions": ["ć"]},
            id="be-two-scripts",
        ),
        pytest.param(
            "mk",
            {"strip_marks": "\u0301", "strip_exceptions": ["Ѓ", "ѓ"]},
            id="mk-exceptions-as-a-list",
        ),
        pytest.param(
            "bg", {"strip_marks": "\u0300\u0301"}, id="bg-lua-pattern"
        ),
        pytest.param(
            "lt", {"strip_marks": "\u0300\u0301\u0303"}, id="lt-module"
        ),
        pytest.param("en", {}, id="en-no-rule"),
        pytest.param("am", {"strip_marks": "\u135d\u135e"}, id="am-script"),
        pytest.param("aa", {}, id="aa-only-main-script"),
        pytest.param(
            "syc",
            {"strip_marks": "\u0331\u0730\u0731\u0732\u0733"},
            id="syc-lua-range",
        ),
    ],
)
def test_strip_rule_parsing(code: str, expected: dict[str, object]) -> None:
    """Each language's strip rule becomes its marks and exceptions."""
    assert _fields(code, "strip_") == expected


def test_strip_modules_names_each_script_a_module_handles() -> None:
    """A module can be the language's rule, a script's, or the fallback."""
    languages = _WIKTIONARY.languages
    scripts = _WIKTIONARY.scripts
    assert strip_modules(languages["lt"], scripts) == ["Latn"]
    assert strip_modules(languages["ar"], scripts) == ["Arab"]
    assert strip_modules(languages["he"], scripts) == ["Hebr"]
    assert strip_modules(languages["am"], scripts) == []
    assert strip_modules(languages["ru"], scripts) == []
    assert strip_modules(languages["bg"], scripts) == []
    assert strip_modules(languages["xga"], scripts) == []


def test_family_proto_language_prefers_explicit_field() -> None:
    """Anglic names Old English; West Germanic falls back to "-pro"."""
    families = _build()["families"]
    assert families["gmw-ang"].get("proto_language") == "ang"
    assert families["gmw"].get("proto_language") == "gmw-pro"
    assert "proto_language" not in families["cel-bry"]


def test_family_iso639_5_needs_wikidata_confirmation() -> None:
    """Only codes Wikidata lists as ISO 639-5 carry the field."""
    families = _build()["families"]
    assert families["gmw"].get("iso639_5") == "gmw"
    assert "iso639_5" not in families["gmw-ang"]
    assert families["gmw-ang"].get("parent") == "gmw"


def test_variety_keeps_parent_and_sources_pass_through() -> None:
    """Varieties keep their parent; the attribution block is preserved."""
    snapshot = _build()
    assert snapshot["varieties"]["la-lat"] == {
        "name": "Late Latin",
        "parent": "la",
        "wikidata_qid": 1503113,
    }
    assert snapshot["sources"] == {"wikidata": "CC0"}


def test_self_parented_family_becomes_a_root() -> None:
    """Wiktionary marks its "not a family" root as its own parent."""
    wiktionary = WiktionaryExports(
        languages={},
        families={"qfa-not": {"1": "not a family", "3": "qfa-not"}},
        varieties={},
        scripts={},
    )
    snapshot = build_snapshot(wiktionary, _WIKIDATA, {}, {})
    assert "parent" not in snapshot["families"]["qfa-not"]
