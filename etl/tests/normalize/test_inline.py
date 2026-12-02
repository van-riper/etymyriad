"""Tests for parsing the <ety:...> chains nested in etymon terms."""

import pytest

from etymyriad.normalize._inline import InlineRelation, inline_relations


def test_term_without_a_chain_has_no_relations() -> None:
    """An id annotation alone states no further ancestry."""
    assert inline_relations("*h₂ey-<id:life>", "ine-pro") == []


def test_chain_yields_one_relation_per_hop() -> None:
    """Real record: en "merchant", enm:marchaunt then Anglo-Norman, Latin."""
    raw = "enm:marchaunt<ety:bor<xno:marchaunt<ety:der<la:mercāns>>>>"

    assert inline_relations(raw, "en") == [
        InlineRelation("xno", "marchaunt", "enm", "marchaunt", "bor", None),
        InlineRelation("la", "mercāns", "xno", "marchaunt", "der", None),
    ]


@pytest.mark.parametrize(
    ("raw", "default_lang", "expected"),
    [
        pytest.param(
            "enm:bi cause<ety:af<by><cause>>",
            "en",
            [
                InlineRelation("enm", "by", "enm", "bi cause", "af", 1),
                InlineRelation("enm", "cause", "enm", "bi cause", "af", 2),
            ],
            id="en-because",
        ),
        pytest.param(
            "ar-<ety:inh<gmw-pro:*uʀ->>",
            "enm",
            [InlineRelation("gmw-pro", "*uʀ-", "enm", "ar-", "inh", None)],
            id="en-a-",
        ),
    ],
)
def test_unprefixed_term_takes_its_parents_language(
    raw: str, default_lang: str, expected: list[InlineRelation]
) -> None:
    """An unprefixed term takes its parent's language, else the default."""
    assert inline_relations(raw, default_lang) == expected


def test_modifiers_before_the_chain_are_ignored() -> None:
    """Real record: gmh "ab", gmh:ab<id:of><ety:inh<goh:ab<id:of>>>."""
    raw = "gmh:ab<id:of><ety:inh<goh:ab<id:of>>>"

    assert inline_relations(raw, "en") == [
        InlineRelation("goh", "ab", "gmh", "ab", "inh", None),
    ]


def test_term_written_only_as_alt_names_the_descendant() -> None:
    """Real record: la "aria", la:<alt:āērea><ety:from<āēr>>."""
    raw = "la:<alt:āērea><ety:from<āēr>>"

    assert inline_relations(raw, "en") == [
        InlineRelation("la", "āēr", "la", "āērea", "from", None),
    ]


def test_term_with_neither_text_nor_alt_has_no_relations() -> None:
    """Real record: en "October", enm:<ety:bor<fro:octobre>>."""
    assert inline_relations("enm:<ety:bor<fro:octobre>>", "en") == []


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param("pt:Gerardo<ety:bor<ger:->>", [], id="pt-Gerardo"),
        pytest.param(
            "pt:kumquat<ety:bor<yue:gam1 gwat1><lit:golden tangerine>>",
            [InlineRelation("yue", "gam1 gwat1", "pt", "kumquat", "bor", None)],
            id="pt-kumquat",
        ),
        pytest.param(
            "enm:dagge<ety:bor<fro:dague><unc:1>>",
            [InlineRelation("fro", "dague", "enm", "dagge", "bor", None)],
            id="en-dag",
        ),
        pytest.param(
            "en:foo<ety:bor<id:bar><tr:baz>>",
            [
                InlineRelation("id", "bar", "en", "foo", "bor", 1),
                InlineRelation("tr", "baz", "en", "foo", "bor", 2),
            ],
            id="id-and-tr-are-languages",
        ),
    ],
)
def test_child_is_a_term_only_when_it_names_a_language(
    raw: str, expected: list[InlineRelation]
) -> None:
    """A "-", <lit:>, or <unc:> child names no term; a language code does."""
    assert inline_relations(raw, "en") == expected


def test_chain_below_a_dash_placeholder_is_kept() -> None:
    """Real record: en "Robert", a Frankish "-" between named ancestors."""
    raw = (
        "xno:Robert<ety:der<frk:-<ety:der"
        "<gmw-pro:Hrōþiberht<ety:inh<gem-pro:Hrōþiberhtaz>>>>>>"
    )

    assert inline_relations(raw, "en") == [
        InlineRelation(
            "gem-pro", "Hrōþiberhtaz", "gmw-pro", "Hrōþiberht", "inh", None
        ),
    ]
