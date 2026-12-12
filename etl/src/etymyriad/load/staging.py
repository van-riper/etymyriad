"""Stream edges, terms, and section claims into staging via COPY."""

import logging
import time
from typing import TYPE_CHECKING

import psycopg

from etymyriad.config import PROGRESS_LOG_INTERVAL
from etymyriad.languages import resolve_language
from etymyriad.load.schema import LOADING_SCHEMA
from etymyriad.model import EtymEdge, SectionClaim, SemanticRelation

if TYPE_CHECKING:
    from collections.abc import Iterable

    from etymyriad.model import GraphItem, Term

_log = logging.getLogger(__name__)

_TERM_STAGE_COLUMNS = (
    "lang_code",
    "headword",
    "section",
    "is_reconstructed",
    "part_of_speech",
    "gloss",
    "tags",
    "etymology_text",
    "categories",
    "has_sense",
    "titled_headword",
    "redirect_headword",
)
_EDGE_STAGE_COLUMNS = (
    "src_lang_code",
    "src_headword",
    "src_section",
    "src_variety_code",
    "dst_lang_code",
    "dst_headword",
    "dst_section",
    "rel_type",
    "anchor",
    "anchor_on_src",
    "piece_order",
    "src_wiktionary_id",
)
_RELATION_STAGE_COLUMNS = (
    "src_lang_code",
    "src_headword",
    "src_section",
    "dst_lang_code",
    "dst_headword",
    "kind",
    "anchor",
)
_CLAIM_STAGE_COLUMNS = (
    "lang_code",
    "headword",
    "section",
    "wiktionary_id",
    "listed_lang_code",
    "listed_headword",
    "reading",
)


def _page_title(term: Term) -> str | None:
    """Spell a reference's headword the way its page title would.

    Returns:
        The headword under its language's strip rule, or None when the
        rule leaves it unchanged or the language is unknown.
    """
    language = resolve_language(term.lang_code)
    if language is None:
        return None
    titled = language.strip_diacritics(term.headword)
    return None if titled == term.headword else titled


def _term_stage_row(term: Term) -> tuple[object, ...]:
    """Flatten a term occurrence plus its at-most-one sense.

    Empty part_of_speech/gloss strings become None, so the merge's
    DISTINCT never splits one sense into two rows. Only a sense-less
    reference gets a page title, since only a reference can fold.

    Returns:
        A tuple in `_TERM_STAGE_COLUMNS` order.

    Raises:
        ValueError: If `term` carries more than one sense; normalize
            never builds one, and dropping extras would lose data.
    """
    if len(term.senses) > 1:
        msg = (
            f"term {term.key} has {len(term.senses)} senses; "
            "staging assumes at most one"
        )
        raise ValueError(msg)
    sense = term.senses[0] if term.senses else None
    return (
        term.lang_code,
        term.headword,
        term.section,
        term.is_reconstructed,
        (sense.part_of_speech or None) if sense else None,
        (sense.gloss or None) if sense else None,
        list(sense.tags) if sense else [],
        term.etymology_text,
        list(term.categories),
        sense is not None,
        None if sense else _page_title(term),
        term.redirect_headword,
    )


def _edge_stage_row(edge: EtymEdge) -> tuple[object, ...]:
    """Flatten an edge into its staging table's column order.

    Returns:
        A tuple in `_EDGE_STAGE_COLUMNS` order.
    """
    return (
        edge.src.lang_code,
        edge.src.headword,
        edge.src.section,
        edge.src.variety_code,
        edge.dst.lang_code,
        edge.dst.headword,
        edge.dst.section,
        edge.rel_type.value,
        edge.anchor,
        edge.anchor_on_src,
        edge.piece_order,
        edge.src_wiktionary_id,
    )


def _relation_stage_row(relation: SemanticRelation) -> tuple[object, ...]:
    """Flatten a relation into its staging table's column order.

    Returns:
        A tuple in `_RELATION_STAGE_COLUMNS` order.
    """
    return (
        relation.src.lang_code,
        relation.src.headword,
        relation.src.section,
        relation.dst.lang_code,
        relation.dst.headword,
        relation.kind.value,
        relation.anchor,
    )


def _claim_stage_row(claim: SectionClaim) -> tuple[object, ...]:
    """Flatten a section claim into its staging table's column order.

    Returns:
        A tuple in `_CLAIM_STAGE_COLUMNS` order.
    """
    listed = claim.listed
    return (
        claim.term.lang_code,
        claim.term.headword,
        claim.term.section,
        claim.wiktionary_id,
        listed.lang_code if listed else None,
        listed.headword if listed else None,
        claim.reading,
    )


def _codes_of(term: Term) -> tuple[str, ...]:
    """Return the term's language code plus its variety code when set."""
    if term.variety_code is None:
        return (term.lang_code,)
    return (term.lang_code, term.variety_code)


def stage_items(
    database_url: str,
    edges: Iterable[GraphItem],
    *,
    log_every: int = PROGRESS_LOG_INTERVAL,
) -> tuple[int, set[str]]:
    """Stream every edge/relation/term/claim into the staging tables.

    Four connections run one COPY each concurrently: a single
    connection can only have one COPY in flight at a time, and an
    edge's src/dst rows and the edge row itself are written in the
    same pass over `edges` rather than separate passes (which would
    need `edges` to be re-iterable). A relation stages its ends the
    same way. A claim stages no term, so it never creates a node or a
    language.

    Args:
        database_url: Postgres connection string.
        edges: The etymology edges to stage, plus any relations, lone
            terms, and section claims.
        log_every: Emit an INFO progress log every this many items.

    Returns:
        The item count and every language and variety code the items
        name.
    """
    seen_codes: set[str] = set()
    count = 0
    started_seconds = time.monotonic()
    term_cols = ", ".join(_TERM_STAGE_COLUMNS)
    edge_cols = ", ".join(_EDGE_STAGE_COLUMNS)
    relation_cols = ", ".join(_RELATION_STAGE_COLUMNS)
    claim_cols = ", ".join(_CLAIM_STAGE_COLUMNS)

    with (
        psycopg.connect(database_url, autocommit=True) as term_conn,
        psycopg.connect(database_url, autocommit=True) as edge_conn,
        psycopg.connect(database_url, autocommit=True) as relation_conn,
        psycopg.connect(database_url, autocommit=True) as claim_conn,
        term_conn.cursor() as term_cur,
        edge_conn.cursor() as edge_cur,
        relation_conn.cursor() as relation_cur,
        claim_conn.cursor() as claim_cur,
        term_cur.copy(
            f"COPY {LOADING_SCHEMA}.stg_term ({term_cols}) FROM STDIN"
        ) as term_copy,
        edge_cur.copy(
            f"COPY {LOADING_SCHEMA}.stg_edge ({edge_cols}) FROM STDIN"
        ) as edge_copy,
        relation_cur.copy(
            f"COPY {LOADING_SCHEMA}.stg_relation ({relation_cols}) FROM STDIN"
        ) as relation_copy,
        claim_cur.copy(
            f"COPY {LOADING_SCHEMA}.stg_section_claim ({claim_cols}) FROM STDIN"
        ) as claim_copy,
    ):
        for item in edges:
            if isinstance(item, EtymEdge):
                term_copy.write_row(_term_stage_row(item.src))
                term_copy.write_row(_term_stage_row(item.dst))
                edge_copy.write_row(_edge_stage_row(item))
                seen_codes.update(_codes_of(item.src))
                seen_codes.update(_codes_of(item.dst))
            elif isinstance(item, SemanticRelation):
                term_copy.write_row(_term_stage_row(item.src))
                term_copy.write_row(_term_stage_row(item.dst))
                relation_copy.write_row(_relation_stage_row(item))
                seen_codes.update(_codes_of(item.src))
                seen_codes.update(_codes_of(item.dst))
            elif isinstance(item, SectionClaim):
                claim_copy.write_row(_claim_stage_row(item))
            else:
                term_copy.write_row(_term_stage_row(item))
                seen_codes.update(_codes_of(item))
            count += 1
            if count % log_every == 0:
                items_per_second = count / (time.monotonic() - started_seconds)
                _log.info(
                    "staged %s items (%s/sec)",
                    f"{count:,}",
                    f"{items_per_second:,.0f}",
                )
    return count, seen_codes
