"""Tests for decoding raw entries into the fields the normalizer reads."""

import json

import msgspec
import pytest

from etymyriad.normalize import WiktextractEntry, field_paths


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
        "categories",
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
        "lang_code",
        "original_title",
        "pos",
        "redirects",
        "senses",
        "senses.alt_of",
        "senses.alt_of.word",
        "senses.categories",
        "senses.form_of",
        "senses.form_of.word",
        "senses.glosses",
        "senses.senseid",
        "senses.tags",
        "word",
    }
