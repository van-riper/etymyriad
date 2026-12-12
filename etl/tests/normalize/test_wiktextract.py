"""Tests for decoding raw entries into the fields the normalizer reads."""

import json

import msgspec
import pytest

from etymyriad.normalize import WiktextractEntry, field_paths
from etymyriad.normalize.wiktextract import section_of


@pytest.mark.parametrize(
    ("raw", "trimmed"),
    [
        pytest.param(
            {
                "word": "aqua",
                "lang_code": "la",
                "translations": [{"word": "water"}],
                "sounds": [{"ipa": "/a.kwa/"}],
            },
            {"word": "aqua", "lang_code": "la"},
            id="undeclared-top-level-keys",
        ),
        pytest.param(
            {
                "word": "wines",
                "lang_code": "en",
                "senses": [
                    {
                        "glosses": ["plural of wine"],
                        "tags": ["form-of", "plural"],
                        "form_of": [{"word": "wine", "extra": "x"}],
                        "senseid": ["en:plural"],
                        "examples": [{"text": "two wines"}],
                    }
                ],
                "etymology_templates": [
                    {
                        "name": "inh",
                        "args": {"1": "en", "2": "enm", "3": "wyn"},
                        "expansion": "Middle English wyn",
                    }
                ],
            },
            {
                "word": "wines",
                "lang_code": "en",
                "senses": [
                    {
                        "glosses": ["plural of wine"],
                        "tags": ["form-of", "plural"],
                        "form_of": [{"word": "wine"}],
                        "senseid": ["en:plural"],
                    }
                ],
                "etymology_templates": [
                    {"name": "inh", "args": {"1": "en", "2": "enm", "3": "wyn"}}
                ],
            },
            id="nested-structs",
        ),
        pytest.param(
            {
                "word": "aqua",
                "lang_code": "la",
                "descendants": [
                    {
                        "word": "acqua",
                        "lang_code": "it",
                        "tags": ["inherited"],
                        "descendants": [
                            {
                                "word": "acqua",
                                "lang_code": "scn",
                                "raw_tags": ["r"],
                            }
                        ],
                    }
                ],
            },
            {
                "word": "aqua",
                "lang_code": "la",
                "descendants": [
                    {
                        "word": "acqua",
                        "lang_code": "it",
                        "descendants": [{"word": "acqua", "lang_code": "scn"}],
                    }
                ],
            },
            id="descendants-at-every-depth",
        ),
    ],
)
def test_decoding_keeps_only_declared_keys(
    raw: dict[str, object], trimmed: dict[str, object]
) -> None:
    """Decoding drops every key the Struct doesn't declare, at any depth."""
    entry = msgspec.json.decode(json.dumps(raw), type=WiktextractEntry)
    assert json.loads(msgspec.json.encode(entry)) == trimmed


def test_field_paths_list_every_field_the_struct_reads() -> None:
    """A new path makes an older sidecar fail, forcing a refilter."""
    assert field_paths() == {
        "antonyms",
        "antonyms.word",
        "categories",
        "coordinate_terms",
        "coordinate_terms.word",
        "derived",
        "derived.descendants",
        "derived.lang_code",
        "derived.word",
        "descendants",
        "descendants.descendants",
        "descendants.lang_code",
        "descendants.word",
        "etymology_number",
        "etymology_templates",
        "etymology_templates.args",
        "etymology_templates.name",
        "etymology_text",
        "holonyms",
        "holonyms.word",
        "hypernyms",
        "hypernyms.word",
        "hyponyms",
        "hyponyms.word",
        "lang_code",
        "meronyms",
        "meronyms.word",
        "original_title",
        "pos",
        "redirects",
        "related",
        "related.word",
        "senses",
        "senses.alt_of",
        "senses.alt_of.word",
        "senses.antonyms",
        "senses.antonyms.word",
        "senses.categories",
        "senses.coordinate_terms",
        "senses.coordinate_terms.word",
        "senses.form_of",
        "senses.form_of.word",
        "senses.glosses",
        "senses.holonyms",
        "senses.holonyms.word",
        "senses.hypernyms",
        "senses.hypernyms.word",
        "senses.hyponyms",
        "senses.hyponyms.word",
        "senses.meronyms",
        "senses.meronyms.word",
        "senses.related",
        "senses.related.word",
        "senses.senseid",
        "senses.synonyms",
        "senses.synonyms.word",
        "senses.tags",
        "synonyms",
        "synonyms.word",
        "word",
    }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param(None, 0, id="missing-is-unspecified"),
        pytest.param("2", 2, id="plain-number-counts"),
        pytest.param("2a", 0, id="trailing-letter-is-unspecified"),
        pytest.param("99999", 0, id="beyond-smallint-is-unspecified"),
        pytest.param("²", 0, id="superscript-digit-is-unspecified"),
    ],
)
def testsection_of(raw: str | None, expected: int) -> None:
    """Only plain numbers within SMALLINT range count as a section."""
    assert section_of(raw) == expected
