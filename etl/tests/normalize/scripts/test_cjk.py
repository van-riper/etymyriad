"""Tests for the rules of words written in Chinese characters."""

from operator import attrgetter
from typing import TYPE_CHECKING, Any

import psycopg
import pytest
from tests.normalize.entries import entry, form_sense, template

from etymyriad.load import load_edges
from etymyriad.model import EtymEdge, RelType, SectionClaim, Term
from etymyriad.normalize import normalize, section_claims
from etymyriad.normalize.edges import edges_from_entry

if TYPE_CHECKING:
    from etymyriad.normalize import WiktextractEntry

ALT_FORM = RelType.ALT_FORM
COMPOUND = RelType.COMPOUND
CONTAINS = RelType.CONTAINS
DERIVED = RelType.DERIVED
INHERITED = RelType.INHERITED
INFLECTION = RelType.INFLECTION


def _edges(record: WiktextractEntry) -> list[EtymEdge]:
    return list(edges_from_entry(record))


def _project(record: WiktextractEntry, *fields: str) -> list[Any]:
    get = attrgetter(*fields)
    return [get(edge) for edge in edges_from_entry(record)]


def _hanja_entry(target: str) -> WiktextractEntry:
    return entry(
        "一",
        "ko",
        template("der", "ko", "ltc", "一", sc="Hant"),
        pos="character",
        senses=[
            {
                "glosses": ["hanja form of 일 (“one”)"],
                **form_sense(target, "hanja"),
            }
        ],
    )


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        pytest.param(
            "일",
            [
                (DERIVED, ("ltc", "一"), ("ko", "一"), False),
                (ALT_FORM, ("ko", "一"), ("ko", "일"), True),
            ],
            id="ko-一",
        ),
        pytest.param(
            "룡/용",
            [
                (DERIVED, ("ltc", "一"), ("ko", "一"), False),
                (ALT_FORM, ("ko", "一"), ("ko", "룡"), True),
                (ALT_FORM, ("ko", "一"), ("ko", "용"), True),
            ],
            id="ko-龍",
        ),
        pytest.param(
            "한 일",
            [(DERIVED, ("ltc", "一"), ("ko", "一"), False)],
            id="phrase-target",
        ),
    ],
)
def test_hanja_form_of_links_the_hanja_to_its_hangul(
    target: str, expected: list[tuple[RelType, object, object, bool]]
) -> None:
    """The Hanja page keeps its own etymology and is cited on src."""
    record = _hanja_entry(target)

    fields = ("rel_type", "src.key", "dst.key", "anchor_on_src")
    assert _project(record, *fields) == expected
    alt_anchors = {
        edge.anchor for edge in _edges(record) if edge.rel_type is ALT_FORM
    }
    assert alt_anchors <= {"senses:0:form_of"}


@pytest.mark.parametrize(
    ("word", "args", "expected"),
    [
        pytest.param(
            "人造人間",
            template("ja-com", "人%造", "じん%ぞう", "人%間", "にん%げん"),
            [("人造", 1), ("人間", 2)],
            id="ja-人造人間",
        ),
        pytest.param(
            "来る",
            template("ja-com", "来", "き", "至る", "いたる", linkto1="来る"),
            [("来る", 1), ("至る", 2)],
            id="ja-来る",
        ),
        pytest.param(
            "入る",
            template(
                "ja-com",
                "這ひ",
                "はひ",
                "入る",
                "いる",
                linkto2="入る#Japanese:_iru",
            ),
            [("這ひ", 1), ("入る", 2)],
            id="ja-入る",
        ),
        pytest.param(
            "男",
            template("ja-com", "おと", "", "子", "こ", linkto="-"),
            [("子", 2)],
            id="ja-男",
        ),
        pytest.param(
            "己",
            template("ja-com", "己", "おの", "-れ"),
            [("己", 1), ("れ", 2)],
            id="ja-己",
        ),
        pytest.param(
            "ジャイアニズム",
            template(
                "ja-com",
                "ジャイアン",
                "",
                "イズム",
                linkto="w:List of Doraemon characters",
            ),
            [("イズム", 2)],
            id="ja-ジャイアニズム",
        ),
    ],
)
def test_ja_compound_links_each_piece_target(
    word: str, args: dict[str, object], expected: list[tuple[str, int]]
) -> None:
    """Terms sit at odd args; linkto overrides, unlinks, or leaves a page."""
    record = entry(word, "ja", args)

    assert _project(record, "src.headword", "piece_order") == expected
    assert set(_project(record, "rel_type", "src.lang_code")) == {
        (COMPOUND, "ja")
    }


@pytest.mark.parametrize(
    ("word", "lang_code", "args", "expected"),
    [
        pytest.param(
            "여성",
            "ko",
            template("ko-etym-sino", "女", "female", "性", "sex"),
            [(COMPOUND, "ko", "女", 1), (COMPOUND, "ko", "性", 2)],
            id="ko-여성",
        ),
        pytest.param(
            "한국어",
            "ko",
            template(
                "ko-etym-sino",
                "^한국(韓國)",
                "Korea",
                "-어(語)",
                "language",
                suffix="어 (語)",
            ),
            [(COMPOUND, "ko", "한국", 1), (COMPOUND, "ko", "-어", 2)],
            id="ko-한국어",
        ),
        pytest.param(
            "가나다라마",
            "ko",
            template(
                "ko-etym-Sino",
                *("家", "", "羅", "", "多", "", "羅", "", "馬", "horse"),
            ),
            [
                (COMPOUND, "ko", "家", 1),
                (COMPOUND, "ko", "羅", 2),
                (COMPOUND, "ko", "多", 3),
                (COMPOUND, "ko", "羅", 4),
                (COMPOUND, "ko", "馬", 5),
            ],
            id="piece-five-at-arg-nine",
        ),
        pytest.param(
            "교재",
            "ko",
            template("ko-etym-Sino", "敎材", "teaching materials"),
            [],
            id="ko-교재",
        ),
        pytest.param(
            "lâm tặc",
            "vi",
            template("vi-etym-sino", "林", "", "賊"),
            [(COMPOUND, "vi", "林", 1), (COMPOUND, "vi", "賊", 2)],
            id="vi-lâm-tặc",
        ),
        *(
            pytest.param(
                "the",
                "vi",
                template("vi-etym-sino", "紗", "", "sa", **{mode: "y"}),
                [(DERIVED, "zh", "紗", None)],
                id=f"vi-the-{mode}",
            )
            for mode in ("hv", "nat", "preMC")
        ),
    ],
)
def test_sino_template_links_each_hanja_piece(
    word: str,
    lang_code: str,
    args: dict[str, object],
    expected: list[tuple[RelType, str, str, int | None]],
) -> None:
    """One piece is the word's own spelling; a reading mode derives from zh."""
    record = entry(word, lang_code, args)

    fields = ("rel_type", "src.lang_code", "src.headword", "piece_order")
    assert _project(record, *fields) == expected


@pytest.mark.parametrize(
    ("word", "args", "expected"),
    [
        pytest.param(
            "일",
            {"1": "yb", "2": "일〯", "3": "ǐl"},
            [("okm", "일〯", None)],
            id="ko-일",
        ),
        pytest.param(
            "두릅",
            {"1": "du", "form": "둘훕"},
            [("ko-ear", "둘훕", None)],
            id="early-modern-work",
        ),
        pytest.param(
            "일곱",
            {"1": "gy", "2": "一急"},
            [("oko", "一急", "oko-lat")],
            id="late-old-work",
        ),
        pytest.param(
            "고슴도치",
            {"1": "使高麗錄", "2": "苦苫", "year": "1123"},
            [("oko", "苦苫", "oko-lat")],
            id="year-before-1300",
        ),
        pytest.param(
            "두꺼비",
            {"1": "Saseong tonghae", "2": "둗거비〮", "4": "1517"},
            [("okm", "둗거비〮", None)],
            id="year-before-1598",
        ),
        pytest.param(
            "고구마",
            {"1": "Mulmyeonggo", "2": "고금아", "4": "1824"},
            [("ko-ear", "고금아", None)],
            id="later-year",
        ),
        pytest.param(
            "어이",
            {"1": "순천김씨묘출토언간", "year": "16c", "2": "어이"},
            [("okm", "어이", None)],
            id="non-numeric-year",
        ),
        pytest.param("일", {}, [], id="no-args"),
        pytest.param("일", {"1": "yb", "3": "ǐl"}, [], id="no-form"),
        pytest.param("일", {"1": "unlisted", "2": "일〯"}, [], id="unknown-work"),
    ],
)
def test_ko_etym_native_takes_the_language_of_the_work(
    word: str,
    args: dict[str, str],
    expected: list[tuple[str, str, str | None]],
) -> None:
    """The work, or else the year, sets the form's language."""
    record = entry(word, "ko", {"name": "ko-etym-native", "args": args})

    fields = ("src.lang_code", "src.headword", "src.variety_code")
    assert _project(record, *fields) == expected
    assert set(_project(record, "rel_type")) <= {INHERITED}


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        *(
            pytest.param(
                entry(
                    word,
                    lang_code,
                    template("der", lang_code, "ltc", "-"),
                    {"name": "ltc-l", "args": ltc_args},
                ),
                [(("ltc", term), "etymology_templates:0:der", None)],
                id=f"{lang_code}-{word}",
            )
            for word, lang_code, ltc_args, term in (
                ("日", "ko", {"1": "日"}, "日"),
                ("数", "ja", {"1": "數", "id": "1+2"}, "數"),
                (
                    "xã hội",
                    "vi",
                    {"1": "社會", "id": "1,1", "2": "festival"},
                    "社會",
                ),
            )
        ),
        pytest.param(
            entry(
                "一",
                "ko",
                template("der", "ko", "ltc", "一"),
                template("ltc-l", "壹"),
            ),
            [(("ltc", "一"), "etymology_templates:0:der", None)],
            id="named-term-wins",
        ),
        pytest.param(
            entry(
                "日",
                "ko",
                template("der", "ko", "ltc", "-"),
                template("okm-l", "날〮", "nál"),
            ),
            [],
            id="no-ltc-l-after",
        ),
        pytest.param(
            entry("底", "ja", template("der", "ja", "ltc", "-")),
            [],
            id="ja-底-nothing-after",
        ),
        pytest.param(
            entry(
                "日",
                "ko",
                template("der", "ko", "och", "-"),
                template("ltc-l", "日"),
            ),
            [],
            id="other-language",
        ),
    ],
)
def test_dash_middle_chinese_term_reads_the_following_ltc_l(
    record: WiktextractEntry,
    expected: list[tuple[tuple[str, str], str, str | None]],
) -> None:
    """The ltc-l's id picks a reading, not a sense, so the edge has none."""
    fields = ("src.key", "anchor", "src_wiktionary_id")
    assert _project(record, *fields) == expected


def _character_entry(
    lang_code: str, word: str, derived: list[str], **fields: object
) -> WiktextractEntry:
    return entry(
        word,
        lang_code,
        pos="character",
        derived=[{"word": listed} for listed in derived],
        **fields,
    )


def _contains_edges(record: WiktextractEntry) -> list[EtymEdge]:
    return [edge for edge in _edges(record) if edge.rel_type is CONTAINS]


def test_compounds_list_links_character_to_each_word_cited_on_src() -> None:
    """Real record: zh "馬" Etymology 4 lists 彼馬, 彼马, 這馬, 这马."""
    record = _character_entry(
        "zh", "馬", ["彼馬", "彼马", "這馬", "这马"], etymology_number="4"
    )

    edges = _contains_edges(record)

    assert [
        (edge.src.key, edge.src.section, edge.dst.key, edge.anchor)
        for edge in edges
    ] == [
        (("zh", "馬"), 4, ("zh", "彼馬"), "derived:0"),
        (("zh", "馬"), 4, ("zh", "彼马"), "derived:1"),
        (("zh", "馬"), 4, ("zh", "這馬"), "derived:2"),
        (("zh", "馬"), 4, ("zh", "这马"), "derived:3"),
    ]
    assert all(edge.anchor_on_src for edge in edges)


@pytest.mark.parametrize(
    ("lang_code", "word", "derived"),
    [
        pytest.param("zh", "火車", ["火車站"], id="multi-character zh"),
        pytest.param("ja", "火", ["火山"], id="ja character"),
        pytest.param("ko", "犬", ["견공"], id="ko hanja"),
    ],
)
def test_other_derived_lists_yield_no_contains_edge(
    lang_code: str, word: str, derived: list[str]
) -> None:
    """Only a zh character's list states that a word contains it."""
    assert _contains_edges(_character_entry(lang_code, word, derived)) == []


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


def _soft_redirect(word: str, target: str) -> WiktextractEntry:
    return entry(word, "zh", pos="soft-redirect", redirects=[target])


def _zh_word(word: str, pos: str = "phrase") -> WiktextractEntry:
    return entry(word, "zh", pos=pos, senses=[{"glosses": ["x"]}])


def _character_entry_with(word: str, derived: list[str]) -> WiktextractEntry:
    return entry(
        word,
        "zh",
        pos="character",
        derived=[{"word": listed} for listed in derived],
    )


def test_compounds_list_links_each_listed_zh_word_once() -> None:
    """Real records: zh "火" and a subset of its Compounds list, in order."""
    fire = entry(
        "火",
        "zh",
        pos="character",
        senses=[{"glosses": ["fire"]}],
        derived=[
            {"word": "一團火"},
            {"word": "一团火"},
            {"word": "一天火"},
            {"word": "十萬火急"},
            {"word": "十万火急"},
            {"word": "火車"},
            {"word": "火车"},
        ],
    )
    train = entry(
        "火車",
        "zh",
        template(
            "etymon", "zh", ":af", "火<id:fire>", "車<id:vehicle>", id="train"
        ),
        pos="noun",
        senses=[{"glosses": ["x"]}],
    )
    entries = [
        _zh_word("一團火", pos="noun"),
        fire,
        _soft_redirect("一团火", "一團火"),
        _zh_word("十萬火急"),
        _soft_redirect("十万火急", "十萬火急"),
        train,
        _soft_redirect("火车", "火車"),
    ]

    contains = [
        (item.src.key, item.dst.key, item.anchor, item.anchor_on_src)
        for item in normalize(entries)
        if isinstance(item, EtymEdge) and item.rel_type is RelType.CONTAINS
    ]

    assert contains == [
        (("zh", "火"), ("zh", "一團火"), "derived:0", True),
        (("zh", "火"), ("zh", "十萬火急"), "derived:3", True),
    ]


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        pytest.param(
            [
                _character_entry_with("月", ["月蝕", "月蚀"]),
                _zh_word("月食", pos="noun"),
                _soft_redirect("月蝕", "月食"),
                _soft_redirect("月蚀", "月蝕"),
            ],
            [(("zh", "月食"), "derived:0")],
            id="zh-月-chain",
        ),
        pytest.param(
            [
                _character_entry_with("月", ["月蝕"]),
                _soft_redirect("月蝕", "月蚀"),
                _soft_redirect("月蚀", "月蝕"),
            ],
            [(("zh", "月蝕"), "derived:0")],
            id="loop",
        ),
        pytest.param(
            [
                _character_entry_with("火", ["一团火"]),
                _soft_redirect("一团火", "一團火"),
            ],
            [(("zh", "一团火"), "derived:0")],
            id="no-entry",
        ),
    ],
)
def test_compounds_list_word_follows_redirects_to_its_page(
    entries: list[WiktextractEntry], expected: list[object]
) -> None:
    """A listed word follows its redirects to a page that exists, once."""
    contains = [
        (item.dst.key, item.anchor)
        for item in normalize(entries)
        if isinstance(item, EtymEdge) and item.rel_type is RelType.CONTAINS
    ]

    assert contains == expected


def test_compounds_list_skips_a_word_that_is_a_form_of_the_character() -> None:
    """Real record: zh 花兒 is "Diminutive of 花", which lists it."""
    flower_diminutive = entry(
        "花兒",
        "zh",
        pos="noun",
        senses=[
            {
                "glosses": ["Diminutive of 花 (huā, “flower”)."],
                "tags": ["diminutive", "form-of"],
                "form_of": [{"word": "花"}],
            }
        ],
    )
    flower = entry(
        "花",
        "zh",
        pos="character",
        derived=[{"word": "花兒"}],
        senses=[{"glosses": ["flower; blossom"]}],
    )

    rel_types = [
        item.rel_type
        for item in normalize([flower, flower_diminutive])
        if isinstance(item, EtymEdge)
    ]

    assert rel_types == [RelType.INFLECTION]


def test_a_hanja_link_loads_onto_the_syllable_section_reading_it(
    db_url: str,
) -> None:
    """The Hanja rule's builder, readings, merge joins, and column agree."""
    hanja = entry(
        "一", "ko", pos="character", senses=[form_sense("일", "hanja")]
    )
    word = entry("일", "ko", pos="noun", etymology_number="1")
    syllable = entry(
        "일",
        "ko",
        pos="syllable",
        etymology_number="2",
        senses=[{"glosses": ["More information", "一: one"]}],
    )

    load_edges(
        db_url, normalize([hanja, word, syllable]), dump_date="2026-09-02"
    )

    with psycopg.connect(db_url) as connection:
        rows = connection.execute(
            "SELECT src.headword, dst.headword, e.rel_type::text,"
            " e.dst_section, e.anchor, e.anchor_on_src FROM edge AS e"
            " JOIN term AS src ON src.id = e.src_term_id"
            " JOIN term AS dst ON dst.id = e.dst_term_id"
        ).fetchall()
    assert rows == [("一", "일", "alt_form", 2, "senses:0:form_of", True)]
