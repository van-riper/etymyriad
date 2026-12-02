"""Tests for the claims an etymology section states about its links."""

from typing import TYPE_CHECKING

import pytest
from tests.normalize.entries import entry, template

from etymyriad.model import SectionClaim, Term
from etymyriad.normalize import section_claims

if TYPE_CHECKING:
    from etymyriad.normalize import WiktextractEntry


def test_unnumbered_entry_states_no_claims() -> None:
    """A page with one etymology has nothing to disambiguate."""
    record = entry(
        "or", "ang", descendants=[{"lang_code": "enm", "word": "or"}]
    )

    assert list(section_claims(record)) == []


def test_section_declares_its_ids() -> None:
    """Real record: en "or" Etymology 3 ("gold", heraldry)."""
    record = entry(
        "or",
        "en",
        template("etymid", "en", "gold"),
        template("etymon", "en", id="tincture"),
        etymology_number="3",
        senses=[{"senseid": ["en:heraldry"]}],
    )

    assert {claim.wiktionary_id for claim in section_claims(record)} == {
        "gold",
        "tincture",
        "heraldry",
    }


def test_section_lists_its_descendants_at_any_depth() -> None:
    """Real record: enm "or" Etymology 1, nested Descendants list."""
    record = entry(
        "or",
        "enm",
        etymology_number="1",
        descendants=[
            {
                "lang_code": "en",
                "word": "or",
                "descendants": [{"lang_code": "sco", "word": "or"}],
            },
            {"lang_code": "yol", "word": "ar"},
        ],
    )
    page = Term("enm", "or", section=1)

    assert list(section_claims(record)) == [
        SectionClaim(page, listed=Term("en", "or")),
        SectionClaim(page, listed=Term("sco", "or")),
        SectionClaim(page, listed=Term("yol", "ar")),
    ]


def test_section_lists_its_derived_terms_in_its_own_language() -> None:
    """Real record: en "-ly" Etymology 1 lists "friendly"."""
    record = entry(
        "-ly", "en", etymology_number="1", derived=[{"word": "friendly"}]
    )

    assert list(section_claims(record)) == [
        SectionClaim(
            Term("en", "-ly", section=1), listed=Term("en", "friendly")
        ),
    ]


def test_starred_descendant_lists_its_unstarred_term() -> None:
    """A listed proto-form keys on the same node its page does."""
    record = entry(
        "bʰer-",
        "ine-pro",
        etymology_number="1",
        descendants=[{"lang_code": "gem-pro", "word": "*beraną"}],
    )

    [claim] = section_claims(record)

    assert claim.listed is not None
    assert claim.listed.key == ("gem-pro", "beraną")


_READING_TABLE = "More information(eumhun reading: 삼 마 (sam ma))"


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry(
                "마",
                "ko",
                pos="syllable",
                etymology_number="7",
                senses=[
                    {"glosses": [_READING_TABLE, "麻: hemp; sesame"]},
                    {"glosses": [_READING_TABLE, "瑪"]},
                    {"glosses": ["More information"]},
                ],
            ),
            [
                SectionClaim(Term("ko", "마", section=7), reading="麻"),
                SectionClaim(Term("ko", "마", section=7), reading="瑪"),
            ],
            id="ko-마-syllable",
        ),
        pytest.param(
            entry(
                "마",
                "ko",
                pos="noun",
                etymology_number="3",
                senses=[{"glosses": ["麻: hemp"]}],
            ),
            [],
            id="ko-마-noun",
        ),
        pytest.param(
            entry(
                "평",
                "ko",
                pos="syllable",
                etymology_number="3",
                senses=[{"tags": ["no-gloss"]}],
            ),
            [],
            id="ko-평-no-gloss",
        ),
    ],
)
def test_section_lists_hanja_readings_only_for_ko_syllables(
    record: WiktextractEntry, expected: list[SectionClaim]
) -> None:
    """Only a ko syllable section lists the Hanja its senses gloss."""
    assert list(section_claims(record)) == expected
