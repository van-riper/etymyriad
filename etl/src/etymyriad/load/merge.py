"""Resolve staged natural keys into term, sense, and edge rows."""

import logging
from typing import TYPE_CHECKING, NamedTuple

from etymyriad.config import UNMAPPED_LOG_LIMIT
from etymyriad.languages import LanguageKind, resolve_language
from etymyriad.load.timing import logged_step

if TYPE_CHECKING:
    from collections.abc import Iterable

    import psycopg

_log = logging.getLogger(__name__)

_LANGUAGE_INSERT_SQL = """
    INSERT INTO language (code, name, kind) VALUES (%s, %s, %s)
"""

_VARIETY_INSERT_SQL = """
    INSERT INTO variety (language_id, code, name)
    SELECT id, %s, %s FROM language WHERE code = %s
"""

_DATASET_INSERT_SQL = "INSERT INTO dataset (dump_date) VALUES (%s)"

_COUNT_EDGES_SQL = """
    SELECT count(*),
           count(*) FILTER (WHERE NOT EXISTS (
               SELECT 1 FROM language WHERE code = e.src_lang_code)
           OR NOT EXISTS (
               SELECT 1 FROM language WHERE code = e.dst_lang_code))
    FROM stg_edge AS e
"""

# One row per distinct (lang, headword) staged anywhere, so the alias
# pass and the term insert both read a deduplicated set. A real entry's
# own flag wins over references: a variety's starred citation can name
# a word that has a real page in its full language. Soft-redirect pages
# that disagree on their target name none.
STAGE_TERM_KEYS_SQL = """
    CREATE UNLOGGED TABLE stg_term_key AS
    SELECT lang_code, headword,
           COALESCE(bool_or(is_reconstructed) FILTER (WHERE has_sense),
                    bool_or(is_reconstructed)) AS is_reconstructed,
           bool_or(has_sense) AS has_sense,
           min(titled_headword) AS titled_headword,
           CASE WHEN count(DISTINCT redirect_headword) = 1
                THEN min(redirect_headword)
           END AS redirect_headword
    FROM stg_term
    GROUP BY lang_code, headword
"""

# Wiktionary writes a macron or breve over a vowel for the reader, then
# cites the same word without it, so a page gets a diacritic-only
# redlink twin (grc "ἔτῠμον" beside the real "ἔτυμον"). For any language,
# only those two marks are stripped: Greek accents and breathings are
# combining marks too, and stripping them would merge distinct words.
# A stub folds into its one real twin, or, with no real twin, into its
# unmarked redlink twin, since Wiktionary titles a page unmarked.
# A stub also folds into the real page its language's own title rule
# names, as ru "вода́" names "вода", and into the one real page a zh
# or ja soft-redirect page points at, as zh "汉" points at "漢".
# Reconstructions are exempt, since a proto-form's macron is a claim
# about vowel length. A stub matching more than one real twin is left
# alone.
STAGE_ALIASES_SQL = r"""
    CREATE UNLOGGED TABLE stg_alias AS
    WITH twin AS (
        SELECT stub.lang_code, stub.headword AS from_headword,
               twin.headword AS to_headword, twin.has_sense
        FROM stg_term_key AS stub
        JOIN stg_term_key AS twin
          ON twin.lang_code = stub.lang_code
         AND NOT twin.is_reconstructed
         AND twin.headword <> stub.headword
         AND translate(normalize(twin.headword, NFD), U&'\0304\0306', '')
           = translate(normalize(stub.headword, NFD), U&'\0304\0306', '')
         AND (twin.has_sense
              OR normalize(twin.headword, NFD) !~ U&'[\0304\0306]')
        WHERE NOT stub.has_sense
          AND NOT stub.is_reconstructed
          AND normalize(stub.headword, NFD) ~ U&'[\0304\0306]'
        UNION
        SELECT stub.lang_code, stub.headword, twin.headword, twin.has_sense
        FROM stg_term_key AS stub
        JOIN stg_term_key AS twin
          ON twin.lang_code = stub.lang_code
         AND twin.headword = stub.titled_headword
         AND twin.has_sense
         AND NOT twin.is_reconstructed
        WHERE NOT stub.has_sense
          AND NOT stub.is_reconstructed
        UNION
        SELECT stub.lang_code, stub.headword, twin.headword, twin.has_sense
        FROM stg_term_key AS stub
        JOIN stg_term_key AS twin
          ON twin.lang_code = stub.lang_code
         AND twin.headword = stub.redirect_headword
         AND twin.has_sense
         AND NOT twin.is_reconstructed
        WHERE NOT stub.has_sense
          AND NOT stub.is_reconstructed
    )
    SELECT lang_code, from_headword,
           COALESCE(min(to_headword) FILTER (WHERE has_sense),
                    min(to_headword)) AS to_headword
    FROM twin
    GROUP BY lang_code, from_headword
    HAVING count(*) FILTER (WHERE has_sense) = 1 OR count(*) = 1
"""

_MERGE_TERMS_SQL = """
    INSERT INTO term (language_id, headword, is_reconstructed)
    SELECT language.id, k.headword, k.is_reconstructed
    FROM stg_term_key AS k
    JOIN language ON language.code = k.lang_code
    WHERE NOT EXISTS (
        SELECT 1 FROM stg_alias AS a
        WHERE a.lang_code = k.lang_code AND a.from_headword = k.headword
    )
"""

_MERGE_SENSES_SQL = """
    INSERT INTO sense (term_id, section, part_of_speech, gloss, tags)
    SELECT DISTINCT term.id, s.section, s.part_of_speech, s.gloss, s.tags
    FROM stg_term AS s
    JOIN language ON language.code = s.lang_code
    JOIN term ON term.language_id = language.id
             AND term.headword = s.headword
    WHERE s.has_sense
"""

_MERGE_ETYMOLOGIES_SQL = """
    INSERT INTO etymology (term_id, section, text)
    SELECT DISTINCT term.id, s.section, s.etymology_text
    FROM stg_term AS s
    JOIN language ON language.code = s.lang_code
    JOIN term ON term.language_id = language.id
             AND term.headword = s.headword
    WHERE s.has_sense AND s.etymology_text IS NOT NULL
"""

_MERGE_CATEGORIES_SQL = """
    INSERT INTO category (name)
    SELECT DISTINCT name
    FROM stg_term AS s, unnest(s.categories) AS name
    WHERE s.has_sense
"""

_MERGE_TERM_CATEGORIES_SQL = """
    INSERT INTO term_category (term_id, category_id)
    SELECT DISTINCT term.id, category.id
    FROM stg_term AS s
    JOIN language ON language.code = s.lang_code
    JOIN term ON term.language_id = language.id
             AND term.headword = s.headword
    CROSS JOIN LATERAL unnest(s.categories) AS entry_category(name)
    JOIN category ON category.name = entry_category.name
    WHERE s.has_sense
"""

# A claim two sections of one page both state names neither, so only
# claims unique to one section survive. The edge merge's planner can
# misjudge its row count as one and nest-loop into these tables, so
# the indexes keep each probe cheap whatever the plan.
STAGE_SECTION_PICKS_SQL = """
    CREATE UNLOGGED TABLE stg_id_section AS
    SELECT lang_code, headword, wiktionary_id, min(section) AS section
    FROM stg_section_claim
    WHERE wiktionary_id IS NOT NULL
    GROUP BY lang_code, headword, wiktionary_id
    HAVING count(DISTINCT section) = 1;

    CREATE UNIQUE INDEX ON stg_id_section (lang_code, headword, wiktionary_id);

    CREATE UNLOGGED TABLE stg_listing_section AS
    SELECT lang_code, headword, listed_lang_code, listed_headword,
           min(section) AS section
    FROM stg_section_claim
    WHERE listed_headword IS NOT NULL
    GROUP BY lang_code, headword, listed_lang_code, listed_headword
    HAVING count(DISTINCT section) = 1;

    CREATE UNIQUE INDEX ON stg_listing_section
        (lang_code, headword, listed_lang_code, listed_headword);

    CREATE UNLOGGED TABLE stg_reading_section AS
    SELECT lang_code, headword, reading, min(section) AS section
    FROM stg_section_claim
    WHERE reading IS NOT NULL
    GROUP BY lang_code, headword, reading
    HAVING count(DISTINCT section) = 1;

    CREATE UNIQUE INDEX ON stg_reading_section (lang_code, headword, reading)
"""

# Only a numbered section states claims, so an id citing a page with
# one section has nothing to pick between and isn't counted.
_UNDECLARED_IDS_SQL = """
    WITH cited AS (
        SELECT e.src_lang_code AS lang_code,
               COALESCE(alias.to_headword, e.src_headword) AS headword,
               e.src_wiktionary_id AS wiktionary_id
        FROM stg_edge AS e
        LEFT JOIN stg_alias AS alias
          ON alias.lang_code = e.src_lang_code
         AND alias.from_headword = e.src_headword
        WHERE e.src_wiktionary_id IS NOT NULL
    )
    SELECT lang_code, headword, wiktionary_id, count(*) AS edges
    FROM cited
    WHERE EXISTS (
        SELECT 1 FROM stg_term AS t
        WHERE t.lang_code = cited.lang_code
          AND t.headword = cited.headword
          AND t.section <> 0
          AND t.has_sense
    )
    AND NOT EXISTS (
        SELECT 1 FROM stg_section_claim AS claim
        WHERE claim.lang_code = cited.lang_code
          AND claim.headword = cited.headword
          AND claim.wiktionary_id = cited.wiktionary_id
    )
    GROUP BY lang_code, headword, wiktionary_id
    ORDER BY edges DESC, lang_code, headword, wiktionary_id
"""

# An edge's src_section comes from the template's own id first, then
# from a Descendants or Derived terms list on the ancestor's page. A
# list names the descendant's headword only, so it can't speak for a
# descendant with several sections of its own. Citations of one
# ancestor from one dst section share a stated section when every
# stated one agrees: an {{etymon}} and an {{inh}} in one section name
# the same ancestor, and only one of them may carry the id.
# Hanja rule copy; see normalize/scripts/cjk.py for the others.
# A Hanja page names only its Hangul headword, so the Hangul section
# declaring the Hanja as its id ({{etymid|ko|一}}) gives the dst_section,
# else the syllable section glossing it as one of its readings. Only an
# alt_form edge is a Hanja link; a Compounds edge is cited on its src too.
# shortcut: lists match the dst headword exactly, so a listed form
# with a macron misses its unmarked page; fold it if spot checks show
# misses.
_MERGE_EDGES_SQL = """
    WITH cited AS (
        SELECT src.id AS src_term_id, dst.id AS dst_term_id,
               COALESCE(dst_id_section.section,
                        dst_reading_section.section, e.dst_section)
                   AS dst_section,
               e.rel_type, variety.id AS src_variety_id,
               e.anchor, e.anchor_on_src, e.piece_order,
               COALESCE(id_section.section, listing_section.section,
                        e.src_section) AS stated_section
        FROM stg_edge AS e
        JOIN language AS src_language ON src_language.code = e.src_lang_code
        JOIN language AS dst_language ON dst_language.code = e.dst_lang_code
        LEFT JOIN stg_alias AS src_alias
          ON src_alias.lang_code = e.src_lang_code
         AND src_alias.from_headword = e.src_headword
        LEFT JOIN stg_alias AS dst_alias
          ON dst_alias.lang_code = e.dst_lang_code
         AND dst_alias.from_headword = e.dst_headword
        JOIN term AS src
          ON src.language_id = src_language.id
         AND src.headword = COALESCE(src_alias.to_headword, e.src_headword)
        JOIN term AS dst
          ON dst.language_id = dst_language.id
         AND dst.headword = COALESCE(dst_alias.to_headword, e.dst_headword)
        LEFT JOIN variety ON variety.code = e.src_variety_code
        LEFT JOIN stg_id_section AS id_section
          ON id_section.lang_code = e.src_lang_code
         AND id_section.headword = src.headword
         AND id_section.wiktionary_id = e.src_wiktionary_id
        LEFT JOIN stg_id_section AS dst_id_section
          ON e.anchor_on_src
         AND e.rel_type = 'alt_form'
         AND e.dst_section = 0
         AND dst_id_section.lang_code = e.dst_lang_code
         AND dst_id_section.headword = dst.headword
         AND dst_id_section.wiktionary_id = src.headword
        LEFT JOIN stg_reading_section AS dst_reading_section
          ON e.anchor_on_src
         AND e.rel_type = 'alt_form'
         AND e.dst_section = 0
         AND dst_reading_section.lang_code = e.dst_lang_code
         AND dst_reading_section.headword = dst.headword
         AND dst_reading_section.reading = src.headword
        LEFT JOIN stg_listing_section AS listing_section
          ON e.dst_section = 0
         AND listing_section.lang_code = e.src_lang_code
         AND listing_section.headword = src.headword
         AND listing_section.listed_lang_code = e.dst_lang_code
         AND listing_section.listed_headword = dst.headword
        WHERE src.id <> dst.id
    ),
    resolved AS (
        SELECT cited.*,
               CASE
                   WHEN stated_section <> 0 THEN stated_section
                   WHEN min(NULLIF(stated_section, 0)) OVER citations
                      = max(NULLIF(stated_section, 0)) OVER citations
                   THEN min(NULLIF(stated_section, 0)) OVER citations
                   ELSE 0
               END AS src_section
        FROM cited
        WINDOW citations AS (
            PARTITION BY src_term_id, dst_term_id, dst_section
        )
    )
    INSERT INTO edge (src_term_id, src_section, dst_term_id, dst_section,
                      rel_type, src_variety_id, anchor, anchor_on_src,
                      piece_order)
    SELECT DISTINCT ON (src_term_id, src_section, dst_term_id, dst_section,
                        rel_type)
           src_term_id, src_section, dst_term_id, dst_section,
           rel_type::edge_type, src_variety_id, anchor, anchor_on_src,
           piece_order
    FROM resolved
    ORDER BY src_term_id, src_section, dst_term_id, dst_section, rel_type,
             split_part(anchor, ':', 2)::int, anchor
"""

# A relation names no variety and no dst section. Two lists can name
# one pair, so the earliest list slot is the citation.
_MERGE_RELATIONS_SQL = """
    INSERT INTO relation (src_term_id, src_section, dst_term_id, kind, anchor)
    SELECT DISTINCT ON (src.id, r.src_section, dst.id, r.kind)
           src.id, r.src_section, dst.id, r.kind::relation_kind, r.anchor
    FROM stg_relation AS r
    JOIN language AS src_language ON src_language.code = r.src_lang_code
    JOIN language AS dst_language ON dst_language.code = r.dst_lang_code
    LEFT JOIN stg_alias AS src_alias
      ON src_alias.lang_code = r.src_lang_code
     AND src_alias.from_headword = r.src_headword
    LEFT JOIN stg_alias AS dst_alias
      ON dst_alias.lang_code = r.dst_lang_code
     AND dst_alias.from_headword = r.dst_headword
    JOIN term AS src
      ON src.language_id = src_language.id
     AND src.headword = COALESCE(src_alias.to_headword, r.src_headword)
    JOIN term AS dst
      ON dst.language_id = dst_language.id
     AND dst.headword = COALESCE(dst_alias.to_headword, r.dst_headword)
    WHERE src.id <> dst.id
    ORDER BY src.id, r.src_section, dst.id, r.kind, r.anchor
"""

# Normalize drops self-loops by node key, so these come from alias
# folding, which can turn two headwords into one term.
_SAME_TERM_EDGES_SQL = """
    SELECT e.src_lang_code,
           COALESCE(src_alias.to_headword, e.src_headword) AS headword,
           count(*) AS edges
    FROM stg_edge AS e
    JOIN language ON language.code = e.src_lang_code
    LEFT JOIN stg_alias AS src_alias
      ON src_alias.lang_code = e.src_lang_code
     AND src_alias.from_headword = e.src_headword
    LEFT JOIN stg_alias AS dst_alias
      ON dst_alias.lang_code = e.dst_lang_code
     AND dst_alias.from_headword = e.dst_headword
    WHERE e.dst_lang_code = e.src_lang_code
      AND COALESCE(dst_alias.to_headword, e.dst_headword)
        = COALESCE(src_alias.to_headword, e.src_headword)
    GROUP BY e.src_lang_code, headword
    ORDER BY edges DESC, e.src_lang_code, headword
"""

_DROP_STAGING_SQL = """
    DROP TABLE stg_term, stg_edge, stg_relation, stg_term_key, stg_alias,
               stg_section_claim, stg_id_section, stg_listing_section,
               stg_reading_section
"""


class MergeCounts(NamedTuple):
    """Edge counts the post-merge gate needs.

    Attributes:
        staged_edges: Rows in stg_edge.
        unknown_language_edges: Staged edges dropped because an end's
            language code isn't in the registry.
    """

    staged_edges: int
    unknown_language_edges: int


type _LanguageRow = tuple[str, str, str]


def _language_rows(
    codes: Iterable[str],
) -> tuple[list[_LanguageRow], list[_LanguageRow]]:
    """Split seen codes into language and variety rows.

    A variety's full language is added even if no term used it
    directly. A code the registry doesn't know gets no row, so the
    merge's joins drop whatever named it.

    Returns:
        (language rows as (code, name, kind), variety rows as
        (code, name, full language code)), each sorted by code.
    """
    languages: dict[str, _LanguageRow] = {}
    varieties: dict[str, _LanguageRow] = {}
    for code in codes:
        language = resolve_language(code)
        if language is None:
            _log.warning("dropping unknown language code %r", code)
            continue
        full_language = language.full_language
        languages[full_language.code] = (
            full_language.code,
            full_language.name,
            full_language.kind.value,
        )
        if language.kind is LanguageKind.VARIETY:
            varieties[language.code] = (
                language.code,
                language.name,
                full_language.code,
            )
    return sorted(languages.values()), sorted(varieties.values())


def _log_undeclared_ids(rows: list[tuple[str, str, str, int]]) -> None:
    """Log edges citing an id no section of the ancestor page declares.

    Wiktionary's own links miss on these too, so they are content
    errors worth reporting upstream.

    Args:
        rows: (lang code, headword, id, edge count), most edges first.
    """
    if not rows:
        return
    top = rows[:UNMAPPED_LOG_LIMIT]
    summary = ", ".join(
        f"{lang_code}:{headword} id={wiktionary_id} ({edges:,})"
        for lang_code, headword, wiktionary_id, edges in top
    )
    _log.info(
        "template ids no section of the ancestor page declares (%s): %s",
        f"{sum(row[3] for row in rows):,}",
        summary,
    )


def _log_same_term_edges(rows: list[tuple[str, str, int]]) -> None:
    """Log edges the merge dropped because both ends are one term.

    Args:
        rows: (lang code, headword, edge count), most edges first.
    """
    if not rows:
        return
    top = rows[:UNMAPPED_LOG_LIMIT]
    summary = ", ".join(
        f"{lang_code}:{headword} ({edges:,})"
        for lang_code, headword, edges in top
    )
    _log.info(
        "dropped same-term edges (%s): %s",
        f"{sum(row[2] for row in rows):,}",
        summary,
    )


def merge_staged_data(
    cursor: psycopg.Cursor, seen_codes: Iterable[str], dump_date: str
) -> MergeCounts:
    """Resolve staged rows into the final tables, inserting each once.

    Args:
        cursor: Cursor whose search_path is `loading`.
        seen_codes: Language and variety codes seen while staging.
        dump_date: The dump's YYYY-MM-DD date, which every citation names.

    Returns:
        The staged edge count and how many were dropped for an unknown
        language code.

    Raises:
        RuntimeError: If the edge count query returns no row.
    """
    language_rows, variety_rows = _language_rows(seen_codes)
    cursor.executemany(_LANGUAGE_INSERT_SQL, language_rows)
    cursor.executemany(_VARIETY_INSERT_SQL, variety_rows)
    cursor.execute(_DATASET_INSERT_SQL, (dump_date,))

    cursor.execute(_COUNT_EDGES_SQL)
    row = cursor.fetchone()
    if row is None:
        msg = "edge count query returned no row"
        raise RuntimeError(msg)
    staged, unknown = row

    for name, sql in (
        ("stage term keys", STAGE_TERM_KEYS_SQL),
        ("stage aliases", STAGE_ALIASES_SQL),
        ("analyze staging", "ANALYZE stg_term_key, stg_alias"),
        ("merge terms", _MERGE_TERMS_SQL),
        ("analyze terms", "ANALYZE term"),
        ("merge senses", _MERGE_SENSES_SQL),
        ("merge etymologies", _MERGE_ETYMOLOGIES_SQL),
        ("merge categories", _MERGE_CATEGORIES_SQL),
        ("merge term categories", _MERGE_TERM_CATEGORIES_SQL),
        ("stage section picks", STAGE_SECTION_PICKS_SQL),
        (
            "analyze section picks",
            "ANALYZE stg_id_section, stg_listing_section, stg_reading_section",
        ),
        ("merge edges", _MERGE_EDGES_SQL),
        ("merge relations", _MERGE_RELATIONS_SQL),
    ):
        with logged_step(name):
            cursor.execute(sql)
    cursor.execute(_UNDECLARED_IDS_SQL)
    _log_undeclared_ids(cursor.fetchall())
    cursor.execute(_SAME_TERM_EDGES_SQL)
    _log_same_term_edges(cursor.fetchall())
    cursor.execute(_DROP_STAGING_SQL)
    return MergeCounts(staged_edges=staged, unknown_language_edges=unknown)
