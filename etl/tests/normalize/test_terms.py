"""Tests for term string cleanup and the terms built from it."""

from typing import TYPE_CHECKING

import pytest
from tests.normalize.entries import entry, form_sense

from etymyriad.model import Sense, Term
from etymyriad.normalize import term_of_entry
from etymyriad.normalize.terms import lang_and_term, referenced_term

if TYPE_CHECKING:
    from etymyriad.normalize import WiktextractEntry


@pytest.mark.parametrize(
    ("record", "gloss"),
    [
        pytest.param(
            entry(
                "berkō",
                "gem-pro",
                pos="noun",
                senses=[
                    {"glosses": ["birch"]},
                    {"glosses": ["name of the rune"]},
                ],
            ),
            "birch",
            id="gem-pro-berkō",
        ),
        pytest.param(
            entry("berkō", "gem-pro", pos="noun"), None, id="no-senses"
        ),
        pytest.param(
            entry(
                "일",
                "ko",
                pos="syllable",
                senses=[
                    {"glosses": ["More information(eumhun reading)", "一: one"]}
                ],
            ),
            "一: one",
            id="ko-일",
        ),
        pytest.param(
            entry(
                "차",
                "ko",
                pos="syllable",
                senses=[
                    {"glosses": ["More information"]},
                    {
                        "glosses": [
                            "More information\n* 且:\n(MC reading)",
                            "* 且",
                        ]
                    },
                ],
            ),
            "* 且",
            id="ko-차",
        ),
    ],
)
def test_gloss_is_the_first_real_gloss(
    record: WiktextractEntry, gloss: str | None
) -> None:
    """The first gloss past any rendered reading table, else None."""
    assert term_of_entry(record).senses[0].gloss == gloss


def test_tags_come_from_the_sense_holding_the_first_gloss() -> None:
    """The tags are those Wiktextract states for the first glossed sense."""
    record = entry(
        "gaol",
        "en",
        pos="noun",
        senses=[
            {"tags": ["no-gloss"]},
            {"glosses": ["A jail."], "tags": ["archaic", "UK"]},
            {"glosses": ["A cell."], "tags": ["slang"]},
        ],
    )
    assert term_of_entry(record).senses[0].tags == ("archaic", "UK")


def test_term_carries_the_entry_etymology_text_verbatim() -> None:
    """The prose is kept as the dump spells it, newlines included."""
    text = "From Old English  gaol.\nSee also jail.\n"
    record = entry("gaol", "en", pos="noun", etymology_text=text)
    assert term_of_entry(record).etymology_text == text


def test_etymology_text_is_none_when_absent_or_empty() -> None:
    """Neither a missing nor an empty text counts as prose."""
    assert term_of_entry(entry("dog", "en")).etymology_text is None
    empty = entry("dog", "en", etymology_text="")
    assert term_of_entry(empty).etymology_text is None


def test_lemma_entry_carries_its_entry_categories() -> None:
    """A lemma keeps the entry's categories, verbatim and in order."""
    record = entry(
        "dog",
        "en",
        pos="noun",
        senses=[{"glosses": ["x"], "categories": ["Sense only"]}],
        categories=["English terms with IPA", "English nouns"],
    )
    assert term_of_entry(record).categories == (
        "English terms with IPA",
        "English nouns",
    )


@pytest.mark.parametrize(
    "senses",
    [
        pytest.param([form_sense("dog")], id="only-form-of"),
        pytest.param([], id="no-senses"),
    ],
)
def test_non_lemma_entry_carries_no_categories(
    senses: list[dict[str, object]],
) -> None:
    """A form-of or sense-less entry stores no categories."""
    record = entry("dogs", "en", senses=senses, categories=["English nouns"])
    assert term_of_entry(record).categories == ()


def test_repeated_categories_collapse() -> None:
    """An entry listing a category twice carries it once."""
    record = entry(
        "dog",
        "en",
        senses=[{"glosses": ["x"]}],
        categories=["A", "B", "A"],
    )
    assert term_of_entry(record).categories == ("A", "B")


def test_tags_are_empty_when_the_sense_states_none() -> None:
    """A sense with no tags stores an empty tuple."""
    record = entry("dog", "en", pos="noun", senses=[{"glosses": ["x"]}])
    assert term_of_entry(record).senses[0].tags == ()


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry("berkō", "gem-pro", pos="noun"),
            ("berkō", True),
            id="gem-pro-berkō",
        ),
        pytest.param(
            entry("*berkō", "gem-pro", pos="noun"),
            ("berkō", True),
            id="gem-pro-*berkō",
        ),
        pytest.param(
            entry("etymology", "en", pos="noun"),
            ("etymology", False),
            id="en-etymology",
        ),
        pytest.param(
            entry(
                "frijaz",
                "gmw-pro",
                original_title="Reconstruction:Proto-West Germanic/frijaz",
            ),
            ("frijaz", True),
            id="gmw-pro-frijaz",
        ),
        pytest.param(
            entry("raven", "gmq-pro"), ("raven", False), id="gmq-pro-raven"
        ),
    ],
)
def test_entry_is_reconstructed_by_code_star_or_namespace(
    record: WiktextractEntry, expected: tuple[str, bool]
) -> None:
    """A proto code, a star, or the Reconstruction namespace flags it."""
    term = term_of_entry(record)
    assert (term.headword, term.is_reconstructed) == expected


def test_headword_strips_wiktextract_pua_markers() -> None:
    """Real record: de "Hackfleisch", with Wiktextract's PUA markers in it."""
    record = entry("Hack\U000f003ffleisch\U000f0041", "de", pos="noun")
    assert term_of_entry(record).headword == "Hackfleisch"


@pytest.mark.parametrize(
    ("raw_lang_code", "raw_term", "headword"),
    [
        pytest.param("fa", "هسته\n<t:nucleus>", "هسته", id="fa-هسته‌ای"),
        pytest.param("la", "exemplum<id:sample>", "exemplum", id="la-exemplum"),
        pytest.param(
            "ine-pro", "*tsel-<id:to sneak>", "tsel-", id="gem-pro-stelaną"
        ),
        pytest.param("en", "un-<id:reversive>", "un-", id="en-unsoiling"),
    ],
)
def test_referenced_term_drops_its_annotation(
    raw_lang_code: str, raw_term: str, headword: str
) -> None:
    """A trailing "<...>" annotation and the space before it are dropped."""
    assert referenced_term(raw_lang_code, raw_term).headword == headword


@pytest.mark.parametrize(
    ("raw_lang_code", "raw_term", "expected"),
    [
        pytest.param(
            "oc-pro",
            "aire",
            Term("oc", "aire", variety_code="oc-pro"),
            id="oc-pro-aire",
        ),
        pytest.param(
            "la-lat",
            "*aquila",
            Term("la", "aquila", is_reconstructed=True, variety_code="la-lat"),
            id="la-lat-aquila",
        ),
        pytest.param(
            "roa-pro",
            "cantare",
            Term(
                "la", "cantare", is_reconstructed=True, variety_code="roa-pro"
            ),
            id="roa-pro-cantare",
        ),
    ],
)
def test_variety_reference_lands_on_the_full_language(
    raw_lang_code: str, raw_term: str, expected: Term
) -> None:
    """A variety files under its full language; oc-pro is no proto code."""
    assert referenced_term(raw_lang_code, raw_term) == expected


def test_referenced_unknown_proto_code_passes_through() -> None:
    """An unknown "-pro" code survives unchanged and stays reconstructed."""
    term = referenced_term("ine-grp-pro", "anḗr")
    assert term.lang_code == "ine-grp-pro"
    assert term.is_reconstructed


def test_entry_lang_code_is_canonicalized() -> None:
    """An entry's own code goes through the registry too."""
    record = entry("खान्देशी", "khn", pos="noun")
    assert term_of_entry(record).lang_code == "ahr"


def test_entry_term_carries_its_section() -> None:
    """An entry term carries its etymology section and first sense."""
    record = entry(
        "bank",
        "en",
        etymology_number="2",
        pos="noun",
        senses=[{"glosses": ["a slope"]}],
    )
    assert term_of_entry(record) == Term(
        "en",
        "bank",
        section=2,
        senses=(Sense(part_of_speech="noun", gloss="a slope"),),
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param("aqua", ("en", "aqua"), id="no-prefix"),
        pytest.param("la:aqua", ("la", "aqua"), id="language-prefix"),
        pytest.param("en-US:color", ("en-US", "color"), id="regional-code"),
        pytest.param("NL.:chēmicus", ("la-new", "chēmicus"), id="NL-period"),
        pytest.param(
            "Forum (plural: Foren)",
            ("en", "Forum (plural: Foren)"),
            id="de-Forenbenutzer-gloss-colon",
        ),
        pytest.param(
            "w:Walking Liberty half dollar<alt:Walk(ing Liberty)>",
            ("en", "w:Walking Liberty half dollar"),
            id="en-Walker-interlink",
        ),
        pytest.param("un-<id:reversive>", ("en", "un-"), id="id-annotation"),
        pytest.param("<alt:*-u>", ("en", "*-u"), id="ine-pro-h₂óyu-alt-only"),
    ],
)
def test_lang_and_term_splits_only_a_real_language_prefix(
    raw: str, expected: tuple[str, str]
) -> None:
    """A colon splits off a language only when a code comes before it."""
    assert lang_and_term(raw, "en") == expected
