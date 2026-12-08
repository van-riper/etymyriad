"""Tests for the root box and root category rules."""

from operator import attrgetter
from typing import TYPE_CHECKING, Any

import pytest
from tests.normalize.entries import entry, template

from etymyriad.model import RelType
from etymyriad.normalize.edges import edges_from_entry

if TYPE_CHECKING:
    from etymyriad.normalize import WiktextractEntry

ROOT = RelType.ROOT


def _project(record: WiktextractEntry, *fields: str) -> list[Any]:
    get = attrgetter(*fields)
    return [get(edge) for edge in edges_from_entry(record)]


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry("גבריאל", "he", template("he-rootbox", "ג־ב־ר", "א־ל")),
            [("he", "ג־ב־ר", None), ("he", "א־ל", None)],
            id="he-גבריאל",
        ),
        pytest.param(
            entry(
                "עבר", "he", template("he-rootbox", "ע־ב־ר", sense="pregnancy")
            ),
            [("he", "ע־ב־ר", "pregnancy")],
            id="he-עבר",
        ),
        pytest.param(
            entry("ܓܚܟܐ", "aii", template("aii-root", "", "ܓ ܚ ܟ")),
            [("aii", "ܓ ܚ ܟ", None)],
            id="aii-ܓܚܟܐ",
        ),
        pytest.param(
            entry("مقلاة", "ar", template("ar-rootbox", "ق ل ي", "ق ل و")),
            [("ar", "ق ل ي", None), ("ar", "ق ل و", None)],
            id="ar-مقلاة",
        ),
    ],
)
def test_root_box_links_each_root(
    record: WiktextractEntry, expected: list[tuple[str, str, str | None]]
) -> None:
    """A box's sense= is the root link's id; an empty root arg is skipped."""
    fields = ("src.lang_code", "src.headword", "src_wiktionary_id")
    assert _project(record, *fields) == expected
    assert set(_project(record, "rel_type")) == {ROOT}


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(
            entry(
                "رشد",
                "ar",
                categories=[
                    "Arabic lemmas",
                    "Arabic terms belonging to the root ر ش د",
                ],
            ),
            [("ar", "ر ش د", None, "categories:1")],
            id="ar-رشد",
        ),
        pytest.param(
            entry(
                "שבוע",
                "he",
                senses=[
                    {
                        "glosses": ["week"],
                        "categories": [
                            "Hebrew lemmas",
                            "Hebrew terms belonging to the root שׁ־ב־ע",
                        ],
                    }
                ],
            ),
            [("he", "שׁ־ב־ע", None, "senses:0:categories:1")],
            id="he-שבוע",
        ),
        pytest.param(
            entry(
                "far",
                "mt",
                categories=["Maltese terms belonging to the root f-w-r"],
            ),
            [("mt", "f-w-r", None, "categories:0")],
            id="mt-far",
        ),
        pytest.param(
            entry(
                "ܝܫܛܐ",
                "syc",
                categories=[
                    "Classical Syriac terms belonging to the root ܘ ܫ ܛ"
                ],
            ),
            [("syc", "ܘ ܫ ܛ", None, "categories:0")],
            id="syc-ܝܫܛܐ",
        ),
        pytest.param(
            entry(
                "वस्तु",
                "sa",
                categories=[
                    "Sanskrit terms belonging to the root वस्",
                    "Sanskrit terms belonging to the root वस् (dwell)",
                ],
            ),
            [
                ("sa", "वस्", None, "categories:0"),
                ("sa", "वस्", "dwell", "categories:1"),
            ],
            id="sa-वस्तु",
        ),
        pytest.param(
            entry(
                "názbąs",
                "nv",
                categories=["Navajo terms belonging to the root -BĄ́Ą́Z (roll)"],
            ),
            [("nv", "-BĄ́Ą́Z", "roll", "categories:0")],
            id="nv-názbąs",
        ),
        pytest.param(
            entry(
                "حبيب",
                "ar",
                categories=[
                    "Arabic terms belonging to the root ح ب ب",
                    "South Levantine Arabic terms belonging to the root ح ب ب",
                ],
            ),
            [("ar", "ح ب ب", None, "categories:0")],
            id="another-languages-root",
        ),
        pytest.param(
            entry(
                "rosa",
                "pi",
                categories=["Pali terms belonging to the root rus"],
            ),
            [],
            id="uncovered-language",
        ),
    ],
)
def test_root_category_links_the_root(
    record: WiktextractEntry,
    expected: list[tuple[str, str, str | None, str]],
) -> None:
    """A root box above Etymology survives only as its category."""
    fields = ("src.lang_code", "src.headword", "src_wiktionary_id", "anchor")
    assert _project(record, *fields) == expected
    assert set(_project(record, "rel_type")) <= {ROOT}
