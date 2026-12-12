"""Tests for resolving staged natural keys into the loaded graph."""

import logging
from pathlib import Path
from typing import LiteralString

import psycopg
import pytest

from etymyriad.load import load_edges
from etymyriad.load.merge import (
    STAGE_ALIASES_SQL,
    STAGE_SECTION_PICKS_SQL,
    STAGE_TERM_KEYS_SQL,
)
from etymyriad.load.schema import rebuild_schema, set_search_path_or_raise
from etymyriad.model import (
    EtymEdge,
    GraphItem,
    RelationKind,
    RelType,
    SectionClaim,
    SemanticRelation,
    Sense,
    Term,
)

_SCHEMA = Path(__file__).resolve().parents[3] / "db" / "schema.sql"

_EN_AQUA = Term("en", "aqua", senses=(Sense("noun", "water"),))


def _load(db_url: str, items: list[GraphItem]) -> None:
    load_edges(db_url, items, dump_date="2026-09-02")


def _rows(db_url: str, sql: LiteralString) -> list[tuple[object, ...]]:
    with psycopg.connect(db_url) as conn:
        return conn.execute(sql).fetchall()


def test_variety_reference_merges_into_full_language_term(
    db_url: str,
) -> None:
    """A variety citation lands on the full language's term."""
    real_la = Term("la", "aqua", senses=(Sense("noun", "water"),))
    via_variety = EtymEdge(
        Term("la", "aqua", variety_code="la-lat"),
        _EN_AQUA,
        RelType.BORROWED,
        anchor="etymology_templates:0:bor",
    )
    _load(db_url, [real_la, via_variety])
    assert _rows(
        db_url,
        """
        SELECT l.code, t.headword FROM term t
        JOIN language l ON l.id = t.language_id ORDER BY l.code
        """,
    ) == [("en", "aqua"), ("la", "aqua")]
    assert _rows(
        db_url,
        """
        SELECT v.code FROM edge e JOIN variety v ON v.id = e.src_variety_id
        """,
    ) == [("la-lat",)]


def test_real_entry_flag_beats_starred_variety_reference(
    db_url: str,
) -> None:
    """A real page's flag wins over a starred variety reference."""
    real_la = Term("la", "cantare", senses=(Sense("verb", "to sing"),))
    starred = EtymEdge(
        Term("la", "cantare", is_reconstructed=True, variety_code="roa-pro"),
        Term("en", "chant"),
        RelType.DERIVED,
        anchor="etymology_templates:0:der",
    )
    _load(db_url, [real_la, starred])
    assert _rows(
        db_url,
        """
        SELECT t.is_reconstructed FROM term t
        JOIN language l ON l.id = t.language_id
        WHERE l.code = 'la' AND t.headword = 'cantare'
        """,
    ) == [(False,)]
    assert _rows(
        db_url,
        """
        SELECT v.code FROM edge e JOIN variety v ON v.id = e.src_variety_id
        """,
    ) == [("roa-pro",)]


def _real(
    lang_code: str, headword: str, *, is_reconstructed: bool = False
) -> Term:
    return Term(
        lang_code,
        headword,
        is_reconstructed=is_reconstructed,
        senses=(Sense("noun", "x"),),
    )


def _cites(src: Term, dst: Term) -> EtymEdge:
    return EtymEdge(
        src, dst, RelType.BORROWED, anchor="etymology_templates:0:bor"
    )


def _graph(
    db_url: str,
) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
    terms = _rows(
        db_url,
        """
        SELECT l.code, t.headword FROM term t
        JOIN language l ON l.id = t.language_id
        ORDER BY l.code COLLATE "C", t.headword COLLATE "C"
        """,
    )
    edges = _rows(
        db_url,
        """
        SELECT s.headword, d.headword FROM edge e
        JOIN term s ON s.id = e.src_term_id
        JOIN term d ON d.id = e.dst_term_id
        ORDER BY s.headword COLLATE "C", d.headword COLLATE "C"
        """,
    )
    return terms, edges


@pytest.mark.parametrize(
    ("items", "terms", "edges"),
    [
        pytest.param(
            [_real("la", "aqua"), _cites(Term("la", "ăqua"), _EN_AQUA)],
            [("en", "aqua"), ("la", "aqua")],
            [("aqua", "aqua")],
            id="la-ăqua",
        ),
        pytest.param(
            [
                _cites(
                    Term("la", "chrȳsanthemum"),
                    _real("en", "chrysanthemum"),
                ),
                _cites(Term("grc", "χρυσάνθεμον"), Term("la", "chrysanthemum")),
            ],
            [
                ("en", "chrysanthemum"),
                ("grc", "χρυσάνθεμον"),
                ("la", "chrysanthemum"),
            ],
            [
                ("chrysanthemum", "chrysanthemum"),
                ("χρυσάνθεμον", "chrysanthemum"),
            ],
            id="la-chrȳsanthemum",
        ),
        pytest.param(
            [
                _real("la", "ōs"),
                _cites(Term("la", "ŏs"), _EN_AQUA),
                _cites(Term("la", "os"), Term("en", "osseous")),
            ],
            [("en", "aqua"), ("en", "osseous"), ("la", "os"), ("la", "ōs")],
            [("os", "osseous"), ("ōs", "aqua")],
            id="la-ŏs-real-beats-stub",
        ),
        pytest.param(
            [
                _real("la", "ōs"),
                _real("la", "os"),
                _cites(Term("la", "ŏs"), _EN_AQUA),
            ],
            [("en", "aqua"), ("la", "os"), ("la", "ōs"), ("la", "ŏs")],
            [("ŏs", "aqua")],
            id="la-ŏs-two-real-twins",
        ),
        pytest.param(
            [
                _real("ine-pro", "os", is_reconstructed=True),
                _cites(Term("ine-pro", "ōs", is_reconstructed=True), _EN_AQUA),
            ],
            [("en", "aqua"), ("ine-pro", "os"), ("ine-pro", "ōs")],
            [("ōs", "aqua")],
            id="ine-pro-ōs",
        ),
        pytest.param(
            [_real("ru", "вода"), _cites(Term("ru", "вода́"), _real("en", "y"))],
            [("en", "y"), ("ru", "вода")],
            [("вода", "y")],
            id="ru-вода́",
        ),
        pytest.param(
            [_real("okm", "일"), _cites(Term("okm", "일〯"), _real("en", "y"))],
            [("en", "y"), ("okm", "일")],
            [("일", "y")],
            id="okm-일〯",
        ),
        pytest.param(
            [_real("nn", "allé"), _real("nn", "alle")],
            [("nn", "alle"), ("nn", "allé")],
            [],
            id="nn-allé",
        ),
        pytest.param(
            [
                _real("sla-pro", "voda", is_reconstructed=True),
                _cites(
                    Term("sla-pro", "vodà", is_reconstructed=True),
                    _real("ru", "вода"),
                ),
            ],
            [("ru", "вода"), ("sla-pro", "voda"), ("sla-pro", "vodà")],
            [("vodà", "вода")],
            id="sla-pro-vodà",
        ),
    ],
)
def test_stub_folds_into_its_one_twin(
    db_url: str,
    items: list[GraphItem],
    terms: list[tuple[str, str]],
    edges: list[tuple[str, str]],
) -> None:
    """A stub folds into its one twin; real entries and protos never fold."""
    _load(db_url, items)
    assert _graph(db_url) == (terms, edges)


def test_alias_folded_same_term_edge_is_dropped_and_logged(
    db_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    """An edge whose ends fold into one term is dropped, and the log says so."""
    real = Term("la", "aqua", senses=(Sense("noun", "water"),))
    folded = EtymEdge(
        Term("la", "ăqua"),
        real,
        RelType.INFLECTION,
        anchor="senses:0:form_of",
    )
    with caplog.at_level(logging.INFO):
        _load(db_url, [real, folded])
    assert _rows(db_url, "SELECT count(*) FROM edge") == [(0,)]
    assert "dropped same-term edges (1): la:aqua (1)" in caplog.text


@pytest.mark.parametrize(
    ("items", "terms", "edges"),
    [
        pytest.param(
            [
                _real("zh", "漢"),
                Term("zh", "汉", redirect_headword="漢"),
                _cites(
                    Term("zh", "汉", redirect_headword="漢"),
                    _real("ja", "漢"),
                ),
            ],
            [("ja", "漢"), ("zh", "漢")],
            [("漢", "漢")],
            id="zh-汉",
        ),
        pytest.param(
            [
                _real("ja", "数"),
                Term("ja", "数", redirect_headword="しばしば"),
                _real("ja", "しばしば"),
            ],
            [("ja", "しばしば"), ("ja", "数")],
            [],
            id="ja-数",
        ),
        pytest.param(
            [
                _cites(
                    Term("zh", "汉", redirect_headword="漢"),
                    _real("ja", "漢"),
                ),
                _cites(Term("zh", "漢"), _real("ko", "漢")),
            ],
            [("ja", "漢"), ("ko", "漢"), ("zh", "汉"), ("zh", "漢")],
            [("汉", "漢"), ("漢", "漢")],
            id="zh-汉-redlink",
        ),
        pytest.param(
            [
                _real("zh", "人"),
                _real("zh", "兒"),
                Term("zh", "儿", redirect_headword="人"),
                Term("zh", "儿", redirect_headword="兒"),
            ],
            [("zh", "人"), ("zh", "儿"), ("zh", "兒")],
            [],
            id="zh-儿",
        ),
    ],
)
def test_soft_redirect_folds_into_the_one_real_page_it_names(
    db_url: str,
    items: list[GraphItem],
    terms: list[tuple[str, str]],
    edges: list[tuple[str, str]],
) -> None:
    """A soft redirect folds a sense-less page into its one real target."""
    _load(db_url, items)
    assert _graph(db_url) == (terms, edges)


def test_sections_land_on_edge_and_sense(db_url: str) -> None:
    """Sections reach the edge and sense rows."""
    dst = Term(
        "en",
        "bank",
        section=2,
        senses=(Sense("noun", "a slope", ("archaic", "UK")),),
    )
    edge = EtymEdge(
        Term("non", "bakki"),
        dst,
        RelType.BORROWED,
        anchor="etymology_templates:0:bor",
    )
    _load(db_url, [edge])
    assert _rows(db_url, "SELECT src_section, dst_section FROM edge") == [
        (0, 2)
    ]
    assert _rows(
        db_url, "SELECT section, part_of_speech, gloss, tags FROM sense"
    ) == [(2, "noun", "a slope", ["archaic", "UK"])]


def _prose_term(headword: str, section: int, text: str | None) -> Term:
    return Term(
        "en",
        headword,
        section=section,
        senses=(Sense("noun", "x"),),
        etymology_text=text,
    )


def test_etymology_text_lands_once_per_distinct_text(db_url: str) -> None:
    """Equal texts share a row, differing ones each keep theirs.

    Unnumbered pages can state several etymologies under section 0, so
    a section is not a key.
    """
    items: list[GraphItem] = [
        _prose_term("bank", 1, "From Old Norse.\n"),
        _prose_term("bank", 1, "From Old Norse.\n"),
        _prose_term("bank", 2, "From Italian."),
        _prose_term("bank", 0, "From Dutch."),
        _prose_term("bank", 0, "From German."),
        _prose_term("bank", 3, None),
        _prose_term("dog", 0, None),
    ]
    _load(db_url, items)
    assert _rows(
        db_url,
        "SELECT t.headword, e.section, e.text FROM etymology e"
        " JOIN term t ON t.id = e.term_id ORDER BY e.section, e.text",
    ) == [
        ("bank", 0, "From Dutch."),
        ("bank", 0, "From German."),
        ("bank", 1, "From Old Norse.\n"),
        ("bank", 2, "From Italian."),
    ]


def test_categories_land_deduplicated_and_joined(db_url: str) -> None:
    """Each category is stored once and joined to every term using it."""
    sense = (Sense("noun", "x"),)
    items: list[GraphItem] = [
        Term("en", "dog", senses=sense, categories=("Animals", "Nouns")),
        Term("en", "dog", section=2, senses=sense, categories=("Nouns",)),
        Term("en", "cat", senses=sense, categories=("Animals",)),
        Term("en", "emu", senses=sense),
    ]
    _load(db_url, items)
    assert _rows(db_url, "SELECT name FROM category ORDER BY name") == [
        ("Animals",),
        ("Nouns",),
    ]
    assert _rows(
        db_url,
        "SELECT t.headword, c.name FROM term_category tc"
        " JOIN term t ON t.id = tc.term_id"
        " JOIN category c ON c.id = tc.category_id"
        " ORDER BY t.headword, c.name",
    ) == [("cat", "Animals"), ("dog", "Animals"), ("dog", "Nouns")]


def test_untagged_sense_stores_an_empty_array(db_url: str) -> None:
    """A sense with no tags lands as an empty array, not NULL."""
    _load(db_url, [Term("en", "dog", senses=(Sense("noun", "a canine"),))])
    assert _rows(db_url, "SELECT tags FROM sense") == [([],)]


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        pytest.param(
            [
                EtymEdge(
                    Term("la", "aqua"),
                    _EN_AQUA,
                    RelType.BORROWED,
                    anchor="etymology_templates:10:bor",
                ),
                EtymEdge(
                    Term("la", "aqua"),
                    _EN_AQUA,
                    RelType.BORROWED,
                    anchor="etymology_templates:2:bor",
                ),
            ],
            [("etymology_templates:2:bor", None)],
            id="anchor-index-sorts-as-a-number",
        ),
        pytest.param(
            [
                EtymEdge(
                    Term("la", "aqua", variety_code="la-lat"),
                    _EN_AQUA,
                    RelType.BORROWED,
                    anchor="etymology_templates:3:bor",
                ),
                EtymEdge(
                    Term("la", "aqua"),
                    _EN_AQUA,
                    RelType.BORROWED,
                    anchor="etymology_templates:0:bor",
                ),
            ],
            [("etymology_templates:0:bor", None)],
            id="variety-follows-the-kept-anchor",
        ),
    ],
)
def test_duplicate_edges_keep_the_lowest_anchor(
    db_url: str, items: list[GraphItem], expected: list[tuple[object, ...]]
) -> None:
    """Duplicate edges collapse to the lowest anchor and its provenance."""
    _load(db_url, items)
    assert _rows(db_url, "SELECT anchor, src_variety_id FROM edge") == expected


def test_unknown_language_edges_are_counted_for_the_gate(
    db_url: str,
) -> None:
    """Edges with an unregistered language are counted, and the gate stops."""
    edge = EtymEdge(
        Term("zzz-notacode", "x"),
        _EN_AQUA,
        RelType.DERIVED,
        anchor="etymology_templates:0:der",
    )
    with pytest.raises(RuntimeError, match="1 of 1 staged edges"):
        _load(db_url, [edge])
    assert _rows(db_url, "SELECT count(*) FROM edge") == [(0,)]


def test_alias_joins_match_on_the_headword(db_url: str) -> None:
    """No twin join falls back to every pair within a language."""
    with psycopg.connect(db_url, autocommit=True) as conn:
        cur = conn.cursor()
        rebuild_schema(cur, _SCHEMA.read_text(encoding="utf-8"))
        set_search_path_or_raise(cur, "loading")
        cur.execute(STAGE_TERM_KEYS_SQL)
        alias_select = STAGE_ALIASES_SQL.split(" AS", 1)[1]
        plan = cur.execute(f"EXPLAIN {alias_select}").fetchall()
    filters = [line for (line,) in plan if "Filter" in line]
    assert filters
    assert not [line for line in filters if " OR (twin" in line]


def test_section_picks_are_indexed_on_their_join_keys(db_url: str) -> None:
    """The edge merge probes the section picks by index, never by scan."""
    with psycopg.connect(db_url, autocommit=True) as conn:
        cur = conn.cursor()
        rebuild_schema(cur, _SCHEMA.read_text(encoding="utf-8"))
        set_search_path_or_raise(cur, "loading")
        cur.execute(STAGE_SECTION_PICKS_SQL)
    assert _rows(
        db_url,
        """
        SELECT t.relname, array_agg(a.attname ORDER BY k.ordinality)::text
        FROM pg_index AS i
        JOIN pg_class AS t ON t.oid = i.indrelid
        JOIN pg_namespace AS n ON n.oid = t.relnamespace
        CROSS JOIN unnest(i.indkey) WITH ORDINALITY AS k(attnum, ordinality)
        JOIN pg_attribute AS a
          ON a.attrelid = t.oid AND a.attnum = k.attnum
        WHERE n.nspname = 'loading'
          AND t.relname IN (
              'stg_id_section', 'stg_listing_section', 'stg_reading_section'
          )
          AND i.indisunique
        GROUP BY i.indexrelid, t.relname
        ORDER BY t.relname
        """,
    ) == [
        ("stg_id_section", "{lang_code,headword,wiktionary_id}"),
        (
            "stg_listing_section",
            "{lang_code,headword,listed_lang_code,listed_headword}",
        ),
        ("stg_reading_section", "{lang_code,headword,reading}"),
    ]


def _or_page(section: int) -> Term:
    return Term("en", "or", section=section, senses=(Sense("conj", "x"),))


def _cites_or(
    dst: Term,
    wiktionary_id: str | None = None,
    anchor: str = "etymology_templates:0:inh",
) -> EtymEdge:
    return EtymEdge(
        Term("en", "or"),
        dst,
        RelType.INHERITED,
        anchor=anchor,
        src_wiktionary_id=wiktionary_id,
    )


_NOR = Term("en", "nor", senses=(Sense("conj", "neither"),))
_NOR_2 = Term("en", "nor", section=2, senses=(Sense("noun", "a gate"),))


def _src_sections(db_url: str) -> list[tuple[object, ...]]:
    return _rows(
        db_url,
        "SELECT src_section, dst_section FROM edge ORDER BY 1, 2",
    )


def test_declared_id_names_the_ancestor_section(db_url: str) -> None:
    """A template's id picks the section that declares it."""
    _load(
        db_url,
        [
            _or_page(1),
            _or_page(3),
            SectionClaim(_or_page(3), wiktionary_id="gold"),
            _cites_or(_NOR, wiktionary_id="gold"),
        ],
    )
    assert _src_sections(db_url) == [(3, 0)]


def test_listing_names_the_ancestor_section(db_url: str) -> None:
    """A section listing the descendant picks that section."""
    _load(
        db_url,
        [
            _or_page(2),
            SectionClaim(_or_page(1), listed=Term("en", "nor")),
            _cites_or(_NOR),
        ],
    )
    assert _src_sections(db_url) == [(1, 0)]


def test_listing_ignores_a_descendant_with_several_sections(
    db_url: str,
) -> None:
    """A listing can't say which of the descendant's sections it means."""
    _load(
        db_url,
        [
            SectionClaim(_or_page(1), listed=Term("en", "nor")),
            _cites_or(_NOR_2),
        ],
    )
    assert _src_sections(db_url) == [(0, 2)]


def test_claims_in_two_sections_name_none(db_url: str) -> None:
    """An id or listing that two sections state stays unresolved."""
    _load(
        db_url,
        [
            SectionClaim(_or_page(1), wiktionary_id="conj"),
            SectionClaim(_or_page(2), wiktionary_id="conj"),
            SectionClaim(_or_page(1), listed=Term("en", "nor")),
            SectionClaim(_or_page(2), listed=Term("en", "nor")),
            _cites_or(_NOR, wiktionary_id="conj"),
        ],
    )
    assert _src_sections(db_url) == [(0, 0)]


def test_declared_id_beats_a_listing(db_url: str) -> None:
    """The template's own id outranks the ancestor page's lists."""
    _load(
        db_url,
        [
            SectionClaim(_or_page(2), wiktionary_id="conj"),
            SectionClaim(_or_page(1), listed=Term("en", "nor")),
            _cites_or(_NOR, wiktionary_id="conj"),
        ],
    )
    assert _src_sections(db_url) == [(2, 0)]


def test_duplicate_citation_takes_its_siblings_section(db_url: str) -> None:
    """A second citation of the ancestor from one section agrees."""
    _load(
        db_url,
        [
            SectionClaim(_or_page(3), wiktionary_id="gold"),
            _cites_or(_NOR, wiktionary_id="gold"),
            _cites_or(_NOR, anchor="etymology_templates:4:etymon"),
        ],
    )
    assert _src_sections(db_url) == [(3, 0)]


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        pytest.param(
            [
                _or_page(1),
                _or_page(2),
                SectionClaim(_or_page(1), wiktionary_id="gold"),
                _cites_or(_NOR, wiktionary_id="gold"),
                _cites_or(_NOR_2, wiktionary_id="silver"),
            ],
            [
                (
                    "template ids no section of the ancestor page declares"
                    " (1): en:or id=silver (1)"
                )
            ],
            id="homograph-page",
        ),
        pytest.param(
            [_or_page(0), _cites_or(_NOR, wiktionary_id="gold")],
            [],
            id="single-section-page",
        ),
    ],
)
def test_undeclared_id_is_logged(
    db_url: str,
    caplog: pytest.LogCaptureFixture,
    items: list[GraphItem],
    expected: list[str],
) -> None:
    """An id no section of a homograph page declares shows up in the log."""
    with caplog.at_level(logging.INFO):
        _load(db_url, items)
    messages = [record.getMessage() for record in caplog.records]
    undeclared = "no section of the ancestor page declares"
    assert [message for message in messages if undeclared in message] == (
        expected
    )


def test_claims_create_no_terms(db_url: str) -> None:
    """A listed term no edge cites never becomes a node."""
    _load(
        db_url,
        [_EN_AQUA, SectionClaim(_or_page(1), listed=Term("fr", "or"))],
    )
    assert _rows(db_url, "SELECT headword FROM term") == [("aqua",)]


def _hangul_il(section: int) -> Term:
    return Term("ko", "일", section=section, senses=(Sense("noun", "x"),))


def _hanja_link(hanja: str) -> EtymEdge:
    return EtymEdge(
        Term("ko", hanja, senses=(Sense("character", "x"),)),
        Term("ko", "일"),
        RelType.ALT_FORM,
        anchor="senses:0:form_of",
        anchor_on_src=True,
    )


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        pytest.param(
            [
                _hangul_il(2),
                _hangul_il(3),
                SectionClaim(_hangul_il(2), wiktionary_id="一"),
                SectionClaim(_hangul_il(3), wiktionary_id="日"),
                _hanja_link("一"),
                _hanja_link("日"),
            ],
            [("一", 2), ("日", 3)],
            id="ko-일-etymid",
        ),
        pytest.param(
            [
                _hangul_il(1),
                _hangul_il(4),
                SectionClaim(_hangul_il(4), reading="一"),
                _hanja_link("一"),
            ],
            [("一", 4)],
            id="ko-일-reading",
        ),
        pytest.param(
            [
                _hangul_il(1),
                _hangul_il(2),
                SectionClaim(_hangul_il(1), reading="一"),
                SectionClaim(_hangul_il(2), wiktionary_id="一"),
                _hanja_link("一"),
            ],
            [("一", 2)],
            id="ko-일-etymid-beats-reading",
        ),
    ],
)
def test_hanja_link_lands_on_the_hangul_section_naming_it(
    db_url: str, items: list[GraphItem], expected: list[tuple[str, int]]
) -> None:
    """An etymid, else a syllable reading, places a Hanja link's dst."""
    _load(db_url, items)
    assert (
        _rows(
            db_url,
            "SELECT src.headword, e.dst_section FROM edge AS e"
            " JOIN term AS src ON src.id = e.src_term_id ORDER BY 1",
        )
        == expected
    )


def test_dst_cited_edge_ignores_the_dst_pages_ids(db_url: str) -> None:
    """The dst page states its own section, so its ids never pick one."""
    _load(
        db_url,
        [
            _NOR_2,
            SectionClaim(_NOR_2, wiktionary_id="or"),
            _cites_or(_NOR),
        ],
    )
    assert _src_sections(db_url) == [(0, 0)]


@pytest.mark.parametrize(
    "declares_the_character",
    [
        pytest.param(False, id="no-claim"),
        pytest.param(True, id="word-section-declares-the-character"),
    ],
)
def test_contains_edge_into_a_word_with_several_entries_loads(
    db_url: str, *, declares_the_character: bool
) -> None:
    """A Compounds list names a word, never one of its sections."""
    character = Term("zh", "馬", section=4, senses=(Sense("character"),))
    word_sections = [
        Term("zh", "這馬", section=section, senses=(Sense("noun"),))
        for section in (1, 2)
    ]
    claims = (
        [SectionClaim(word_sections[1], wiktionary_id="馬")]
        if declares_the_character
        else []
    )
    listing = EtymEdge(
        character,
        Term("zh", "這馬"),
        RelType.CONTAINS,
        anchor="derived:2",
        anchor_on_src=True,
    )
    _load(db_url, [*word_sections, *claims, listing])
    assert _rows(
        db_url,
        "SELECT rel_type::text, src_section, dst_section, anchor,"
        " anchor_on_src FROM edge",
    ) == [("contains", 4, 0, "derived:2", True)]


def test_relation_loads_with_its_citation_and_makes_a_redlink(
    db_url: str,
) -> None:
    """A relation to a word with no page loads, and stays off the tree."""
    relation = SemanticRelation(
        "en",
        "big",
        "large",
        RelationKind.SYNONYM,
        anchor="synonyms:0",
        src_section=2,
    )
    real_big = Term("en", "big", section=2, senses=(Sense("adj", "x"),))
    _load(db_url, [real_big, relation])
    assert _rows(
        db_url,
        """
        SELECT s.headword, r.src_section, d.headword, r.kind, r.anchor
        FROM relation r
        JOIN term s ON s.id = r.src_term_id
        JOIN term d ON d.id = r.dst_term_id
        """,
    ) == [("big", 2, "large", "synonym", "synonyms:0")]
    assert _rows(db_url, "SELECT count(*) FROM edge") == [(0,)]
    assert _rows(db_url, "SELECT count(*) FROM pickable_term") == [(0,)]
