"""Tests for the edges an entry's form-of and alt-of senses state."""

from typing import TYPE_CHECKING

import pytest
from tests.normalize.entries import alt_sense, entry, form_sense, template

from etymyriad.model import RelationKind, RelType, Term
from etymyriad.normalize.edges import edges_from_entry
from etymyriad.normalize.forms import (
    edges_from_form_of,
    relations_from_entry,
)

if TYPE_CHECKING:
    from etymyriad.normalize import WiktextractEntry


@pytest.mark.parametrize(
    ("form_of", "expected_lemma"),
    [
        pytest.param("реформува́ти impf or pf", "реформува́ти", id="uk-aspects"),
        pytest.param("stát pf", "stát", id="cs-aspect"),
        pytest.param("labb n", "labb", id="sv-gender"),
        pytest.param("дух m inan", "дух", id="uk-gender-and-animacy"),
        pytest.param("amigo m or f by sense", "amigo", id="by-sense"),
        pytest.param("Kampf", "Kampf", id="de-pf-inside-the-word"),
    ],
)
def test_form_of_drops_the_label_after_its_lemma(
    form_of: str, expected_lemma: str
) -> None:
    """Wiktextract appends the template's gender or aspect to the lemma."""
    record = entry("x", "uk", senses=[form_sense(form_of)])

    (edge,) = edges_from_form_of(record, Term("uk", "x"))

    assert edge.src.headword == expected_lemma


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry("adamantem", "la", senses=[form_sense("adamās")]),
            [(RelType.INFLECTION, "la", "adamās", "senses:0:form_of")],
            id="la-adamantem",
        ),
        pytest.param(
            entry("-ito", "es", senses=[form_sense("diminutive suffix")]),
            [],
            id="form-of-a-phrase",
        ),
        pytest.param(
            entry(
                "pyr-",
                "en",
                senses=[alt_sense("pyro-", "alt-of", "alternative")],
            ),
            [(RelType.ALT_FORM, "en", "pyro-", "senses:0:alt_of")],
            id="en-pyr-",
        ),
        pytest.param(
            entry(
                "hemo-",
                "en",
                senses=[alt_sense("haemo-", "US", "alt-of", "standard")],
            ),
            [(RelType.ALT_FORM, "en", "haemo-", "senses:0:alt_of")],
            id="en-hemo-",
        ),
        pytest.param(
            entry("pyr-", "en", senses=[alt_sense("pyro-", "alternative")]),
            [],
            id="alt-of-without-its-tag",
        ),
        pytest.param(
            entry(
                "TTYL", "en", senses=[alt_sense("ttyl", "alt-of", "acronym")]
            ),
            [],
            id="alt-of-blocked-acronym",
        ),
        pytest.param(
            entry(
                "TTYL",
                "en",
                senses=[alt_sense("ttyl", "alt-of", "romanization")],
            ),
            [],
            id="alt-of-blocked-romanization",
        ),
        pytest.param(
            entry(
                "ttyl",
                "en",
                senses=[
                    alt_sense("talk to you later", "alt-of", "alternative")
                ],
            ),
            [],
            id="alt-of-a-phrase",
        ),
        pytest.param(
            entry(
                "baked",
                "en",
                template("inh", "en", "gem-pro", "*bakan"),
                senses=[form_sense("bake")],
            ),
            [(RelType.INFLECTION, "en", "bake", "senses:0:form_of")],
            id="en-baked",
        ),
        pytest.param(
            entry(
                "avvertito",
                "it",
                template("der", "it", "la", "", "advertere"),
                senses=[{"glosses": ["warned"]}, form_sense("avvertire")],
            ),
            [
                (
                    RelType.DERIVED,
                    "la",
                    "advertere",
                    "etymology_templates:0:der",
                ),
                (RelType.INFLECTION, "it", "avvertire", "senses:1:form_of"),
            ],
            id="it-avvertito",
        ),
    ],
)
def test_form_and_alt_senses_link_their_target(
    record: WiktextractEntry, expected: list[tuple[RelType, str, str, str]]
) -> None:
    """A page of only form-of senses drops its own etymology templates."""
    edges = list(edges_from_entry(record))
    assert [
        (edge.rel_type, edge.src.lang_code, edge.src.headword, edge.anchor)
        for edge in edges
    ] == expected
    assert {edge.dst.headword for edge in edges} <= {record.word}


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry(
                "big",
                "en",
                etymology_number="2",
                synonyms=[{"word": "large"}, {"word": "-"}],
                related=[{"word": "bigger"}],
                coordinate_terms=[{"word": "tall"}],
                senses=[
                    {
                        "glosses": ["x"],
                        "antonyms": [{"word": "small"}],
                        "hypernyms": [{"word": "size"}],
                        "hyponyms": [{"word": "huge"}],
                        "meronyms": [{"word": "part"}],
                        "holonyms": [{"word": "whole"}],
                    }
                ],
            ),
            [
                (RelationKind.SYNONYM, "large", 2, "synonyms:0"),
                (RelationKind.RELATED, "bigger", 2, "related:0"),
                (RelationKind.COORDINATE_TERM, "tall", 2, "coordinate_terms:0"),
                (RelationKind.ANTONYM, "small", 2, "senses:0:antonyms:0"),
                (RelationKind.HYPERNYM, "size", 2, "senses:0:hypernyms:0"),
                (RelationKind.HYPONYM, "huge", 2, "senses:0:hyponyms:0"),
                (RelationKind.MERONYM, "part", 2, "senses:0:meronyms:0"),
                (RelationKind.HOLONYM, "whole", 2, "senses:0:holonyms:0"),
            ],
            id="en-big",
        ),
        pytest.param(
            entry("big", "en", synonyms=[{"word": "big"}]),
            [],
            id="a-word-is-no-synonym-of-itself",
        ),
    ],
)
def test_relations_link_an_entry_to_each_listed_word(
    record: WiktextractEntry,
    expected: list[tuple[RelationKind, str, int, str]],
) -> None:
    """Entry and sense lists give relations anchored on their list slot."""
    relations = list(relations_from_entry(record))
    assert [
        (r.kind, r.dst.headword, r.src.section, r.anchor) for r in relations
    ] == expected
    assert {r.src.key for r in relations} <= {(record.lang_code, record.word)}
    assert {r.dst.lang_code for r in relations} <= {record.lang_code}
