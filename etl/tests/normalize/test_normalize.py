"""Tests for the normalization layer's top-level orchestration."""

import logging
from typing import TYPE_CHECKING

import pytest
from tests.normalize.entries import entry, template

from etymyriad.model import EtymEdge, RelType, SectionClaim, Term
from etymyriad.normalize import normalize
from etymyriad.normalize.edges import MAPPED_TEMPLATES
from etymyriad.normalize.templates import IGNORED_TEMPLATES

if TYPE_CHECKING:
    from etymyriad.model import GraphItem
    from etymyriad.normalize import WiktextractEntry

ALT_FORM = RelType.ALT_FORM
INFLECTION = RelType.INFLECTION


def test_normalize_yields_lone_term_when_entry_has_no_edges() -> None:
    """An entry naming no ancestor still loads as its own term."""
    record = entry(
        "con",
        "en",
        template("unk", "en"),
        etymology_number="3",
        pos="noun",
        senses=[{"glosses": ["A confidence trick."]}],
    )

    items = list(normalize([record]))

    assert len(items) == 1
    assert isinstance(items[0], Term)
    assert items[0].headword == "con"
    assert items[0].senses


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry("暗い", "ja", pos="soft-redirect", redirects=["くらい"]),
            [Term("ja", "暗い", redirect_headword="くらい")],
            id="ja-暗い",
        ),
        pytest.param(
            entry(
                "kun",
                "nan-hbl",
                pos="soft-redirect",
                redirects=["君", "軍"],
                senses=[{"tags": ["no-gloss"]}],
            ),
            [],
            id="nan-hbl-kun",
        ),
    ],
)
def test_lone_soft_redirect_loads_only_with_one_target(
    record: WiktextractEntry, expected: list[GraphItem]
) -> None:
    """A redirect loads only when it names one target it can fold into."""
    assert list(normalize([record])) == expected


def test_normalize_yields_the_claims_a_numbered_section_states() -> None:
    """Real record: enm "or" Etymology 1 lists en "or" as a descendant."""
    record = entry(
        "or",
        "enm",
        etymology_number="1",
        pos="conj",
        descendants=[{"lang_code": "en", "word": "or"}],
    )

    claims = [i for i in normalize([record]) if isinstance(i, SectionClaim)]

    assert claims == [
        SectionClaim(Term("enm", "or", section=1), listed=Term("en", "or"))
    ]


def _form_of(word: str, lang_code: str, lemma: str) -> WiktextractEntry:
    return entry(
        word,
        lang_code,
        senses=[{"tags": ["form-of"], "form_of": [{"word": lemma}]}],
    )


def _lemma(word: str, lang_code: str) -> WiktextractEntry:
    return entry(word, lang_code, senses=[{"glosses": ["a lemma"]}])


def _summary(item: GraphItem) -> object:
    if isinstance(item, EtymEdge):
        return (item.rel_type, item.src.key, item.dst.key)
    if isinstance(item, Term):
        return item.key
    return item


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        pytest.param(
            [_form_of("signaturus", "la", "signō"), _lemma("signo", "la")],
            [
                ("la", "signaturus"),
                ("la", "signo"),
                (INFLECTION, ("la", "signō"), ("la", "signaturus")),
            ],
            id="la-signaturus",
        ),
        pytest.param(
            [_form_of("adamantem", "la", "adamās")],
            [("la", "adamantem")],
            id="la-adamantem-no-page",
        ),
        pytest.param(
            [_form_of("пече", "bg", "пека́"), _lemma("пека", "bg")],
            [
                ("bg", "пече"),
                ("bg", "пека"),
                (INFLECTION, ("bg", "пека"), ("bg", "пече")),
            ],
            id="bg-пече",
        ),
        pytest.param(
            [
                _form_of("alleen", "nn", "allé"),
                _lemma("allé", "nn"),
                _lemma("alle", "nn"),
            ],
            [
                ("nn", "alleen"),
                ("nn", "allé"),
                ("nn", "alle"),
                (INFLECTION, ("nn", "allé"), ("nn", "alleen")),
            ],
            id="nn-alleen",
        ),
        pytest.param(
            [
                entry(
                    "hemo-",
                    "en",
                    senses=[
                        {
                            "tags": ["US", "alt-of", "morpheme", "standard"],
                            "alt_of": [{"word": "haemo-"}],
                        }
                    ],
                )
            ],
            [(ALT_FORM, ("en", "haemo-"), ("en", "hemo-"))],
            id="en-hemo-alt-form",
        ),
        pytest.param(
            [_form_of("foos", "zzz", "foo")],
            [("zzz", "foos")],
            id="unregistered-language",
        ),
    ],
)
def test_form_links_to_its_lemmas_page(
    entries: list[WiktextractEntry], expected: list[object]
) -> None:
    """A form links to the page its lemma has, as cited or as titled."""
    assert [_summary(item) for item in normalize(entries)] == expected


_SELF_LOOP_ENTRIES = [
    entry("de", "lmo", template("inh", "lmo", "lmo-old", "de")),
    entry(
        "matreira",
        "pt",
        template("der", "pt", "pt", "matreira"),
        etymology_number="2",
    ),
    entry("x", "en", template("m", "en", "x")),
    _form_of("can", "gd", "can"),
]


@pytest.mark.parametrize(
    ("entries", "kept", "logged"),
    [
        pytest.param(
            [
                entry(
                    "matreira",
                    "pt",
                    template("bor+", "pt", "kea", "matrêra"),
                    template("der", "pt", "pt", "matreira", pos="etymology 1"),
                    pos="noun",
                )
            ],
            [("kea", "matrêra")],
            "dropped self-loop edges (1): same term (1)",
            id="pt-matreira",
        ),
        pytest.param(
            _SELF_LOOP_ENTRIES,
            [],
            "dropped self-loop edges (4): "
            "variety (1), section (1), same term (1), inflection (1)",
            id="lmo-de-and-every-other-kind",
        ),
    ],
)
def test_normalize_drops_and_logs_an_edge_from_a_term_to_itself(
    entries: list[WiktextractEntry],
    kept: list[tuple[str, str]],
    logged: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A self-loop is no edge, and the log counts each kind dropped."""
    with caplog.at_level(logging.INFO):
        items = list(normalize(entries))

    edges = [item.src.key for item in items if isinstance(item, EtymEdge)]
    assert edges == kept
    assert [
        message
        for message in caplog.messages
        if message.startswith("dropped self-loop")
    ] == [logged]


_PARSE_NODE_REPR = (
    "['fr:abandon<ref:', <TEMPLATE(['R:pl:WSWO']){} >, ' !!! ', "
    "<TEMPLATE(['R:pl:SJPD']){} >, '>']"
)


@pytest.mark.parametrize(
    ("entries", "logged"),
    [
        pytest.param(
            [entry("x", "en", template("zz-new", "en"))] * 2,
            ["zz-new (2)"],
            id="new-template",
        ),
        pytest.param(
            [entry("x", "en", template("etymon", "en", ":zz-new", "de:Braut"))],
            ["etymon:zz-new (1)"],
            id="etymon-code",
        ),
        pytest.param(
            [
                entry(
                    "x",
                    "en",
                    template(
                        "etymon",
                        "en",
                        ":bor",
                        "enm:dagge<ety:zz-new<fro:dague>>",
                    ),
                )
            ],
            ["etymon:zz-new (1)"],
            id="inline-keyword",
        ),
        pytest.param(
            [
                entry(
                    "abandon",
                    "pl",
                    template("ety", "pl", ":zz-new", _PARSE_NODE_REPR),
                )
            ],
            [],
            id="ety-stringified-copy",
        ),
    ],
)
def test_normalize_logs_what_it_neither_maps_nor_ignores(
    entries: list[WiktextractEntry],
    logged: list[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A new template or etymon code shows up in the log, not dropped."""
    with caplog.at_level(logging.INFO):
        list(normalize(entries))

    assert [
        message.split(": ", 1)[1]
        for message in caplog.messages
        if message.startswith("unmapped etymology templates")
    ] == logged


@pytest.mark.parametrize(
    ("name", "args"),
    [
        pytest.param("cog", ("de", "Wein"), id="cog"),
        pytest.param("displaced", ("enm", "ȝetæl"), id="en-number"),
    ],
)
def test_normalize_does_not_log_an_ignored_template(
    name: str, args: tuple[str, ...], caplog: pytest.LogCaptureFixture
) -> None:
    """A template that names no ancestor is dropped without a log line."""
    with caplog.at_level(logging.INFO):
        list(normalize([entry("x", "en", template(name, *args))]))

    assert name not in caplog.text


def test_ignored_templates_overlap_no_mapped_template() -> None:
    """A template is either mapped or ignored, never both."""
    assert not MAPPED_TEMPLATES & IGNORED_TEMPLATES


@pytest.mark.parametrize(
    "dropped_template",
    [
        pytest.param(template("inh", "en", ""), id="directional"),
        pytest.param(template("root", "en", ""), id="root"),
        pytest.param(template("m", "", "word"), id="mention"),
        pytest.param(template("clipping", "", "word"), id="single-source"),
        pytest.param(template("suffix", "", "word", "ly"), id="affix-family"),
    ],
)
def test_normalize_logs_templates_naming_no_language(
    dropped_template: dict[str, object], caplog: pytest.LogCaptureFixture
) -> None:
    """A template naming no language adds no edge and is counted."""
    name = dropped_template["name"]

    with caplog.at_level(logging.INFO):
        items = list(normalize([entry("x", "en", dropped_template)]))

    assert not [item for item in items if isinstance(item, EtymEdge)]
    assert [
        message.split(": ", 1)[1]
        for message in caplog.messages
        if message.startswith("templates naming no language")
    ] == [f"{name} (1)"]
