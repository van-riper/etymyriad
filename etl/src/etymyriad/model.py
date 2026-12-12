"""The graph model. Mirrors `db/schema.sql` exactly.

A `Term` is a node. An `EtymEdge` is a directed ancestor -> descendant
relation. Both are frozen so they can be deduplicated in sets before loading.
A `SemanticRelation` is a synonym, antonym, or similar link that tree
walks never read. A `SectionClaim` is never stored: the loader reads it
to tell which etymology section of an ancestor an edge means.
"""

from dataclasses import dataclass
from enum import StrEnum


class RelType(StrEnum):
    """Etymological relation types, matching the edge_type SQL enum."""

    INHERITED = "inherited"
    BORROWED = "borrowed"
    LEARNED_BORROWING = "learned_borrowing"
    SEMI_LEARNED_BORROWING = "semi_learned_borrowing"
    DERIVED = "derived"
    ROOT = "root"
    AFFIX = "affix"
    COMPOUND = "compound"
    CALQUE = "calque"
    MENTION = "mention"
    SURFACE_ANALYSIS = "surface_analysis"
    INFLECTION = "inflection"
    BLEND = "blend"
    SHORTENING = "shortening"
    UNIVERBATION = "univerbation"
    INFLUENCE = "influence"
    REDUPLICATION = "reduplication"
    METATHESIS = "metathesis"
    TRANSLITERATION = "transliteration"
    SEMANTIC_LOAN = "semantic_loan"
    ALT_FORM = "alt_form"
    CONTAINS = "contains"


class RelationKind(StrEnum):
    """Semantic relation kinds, matching the relation_kind SQL enum."""

    SYNONYM = "synonym"
    ANTONYM = "antonym"
    HYPERNYM = "hypernym"
    HYPONYM = "hyponym"
    MERONYM = "meronym"
    HOLONYM = "holonym"
    RELATED = "related"
    COORDINATE_TERM = "coordinate_term"


MAX_SECTION = 32_767


@dataclass(frozen=True, slots=True)
class Sense:
    """One originating Wiktextract entry's part of speech and gloss.

    Attributes:
        part_of_speech: Wiktextract's `pos`, when known.
        gloss: The entry's first gloss, or None.
        tags: The tags Wiktionary states for the sense holding that
            gloss (archaic, slang, UK, ...), verbatim.
    """

    part_of_speech: str | None = None
    gloss: str | None = None
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Term:
    """A headword in one language, as one occurrence names it.

    A term is a graph node; `section` and `variety_code` describe the
    occurrence, not the node, and land on the edge or sense row that
    carries them.

    Attributes:
        lang_code: The full language's Wiktionary code, never a variety.
        headword: Surface form, e.g. "aqua", "wréh₂ds" (star stripped).
        section: The "Etymology N" section this occurrence names, or 0
            when the source names none.
        is_reconstructed: True for a proto-form.
        variety_code: The etymology-only variety a template named (e.g.
            "la-lat"), or None.
        senses: The entry's own senses; empty for a template reference.
        etymology_text: The entry's etymology prose, verbatim, or None.
        categories: The entry's own categories, for a lemma entry only.
        redirect_headword: The one same-language page a soft-redirect
            page points readers to, or None.
    """

    lang_code: str
    headword: str
    section: int = 0
    is_reconstructed: bool = False
    variety_code: str | None = None
    senses: tuple[Sense, ...] = ()
    etymology_text: str | None = None
    categories: tuple[str, ...] = ()
    redirect_headword: str | None = None

    def __post_init__(self) -> None:
        """Reject a section Postgres's SMALLINT can't hold.

        Raises:
            ValueError: If section is negative or above 32767.
        """
        if not 0 <= self.section <= MAX_SECTION:
            msg = f"Term.section must be 0..{MAX_SECTION}, got {self.section}"
            raise ValueError(msg)

    @property
    def key(self) -> tuple[str, str]:
        """The (lang_code, headword) pair deciding the node's identity."""
        return self.lang_code, self.headword


@dataclass(frozen=True, slots=True)
class EtymEdge:
    """A directed, typed, cited relation between two terms.

    Attributes:
        src: The ancestor occurrence.
        dst: The descendant occurrence.
        rel_type: The relation type.
        anchor: Where on the citing page the relation is stated, e.g.
            "etymology_templates:0:af" or "senses:2:form_of". Never empty.
        anchor_on_src: True when the src page states the relation, not
            the dst page: a Hanja page names the Hangul word it spells,
            and a zh character's Compounds list names the words written
            with it.
        piece_order: The 1-based morpheme position, or None.
        src_wiktionary_id: The id the template gives the ancestor
            (`id=`, `idN=`, or `<id:...>`), which names one etymology or
            sense on the ancestor's page; None when it gives none.
    """

    src: Term
    dst: Term
    rel_type: RelType
    anchor: str = ""
    piece_order: int | None = None
    src_wiktionary_id: str | None = None
    anchor_on_src: bool = False

    def __post_init__(self) -> None:
        """Reject an uncited edge.

        Raises:
            ValueError: If anchor is empty.
        """
        if not self.anchor:
            msg = "EtymEdge.anchor must be non-empty (every edge is cited)"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class SemanticRelation:
    """A cited link between two words of one language, outside the tree.

    Stored flat, not as two `Term`s, so each edge file line names every
    word once. `src` and `dst` rebuild the terms the loader stages.

    Attributes:
        lang_code: The language of both words.
        src_headword: The entry whose page lists the relation.
        dst_headword: The listed word.
        kind: What the listed word is to the entry's word.
        anchor: Where on the citing page the relation is listed, e.g.
            "synonyms:0" or "senses:2:antonyms:1". Never empty.
        src_section: The entry's etymology section, or 0.
        src_is_reconstructed: True when the entry is a proto-form.
        dst_is_reconstructed: True when the listed word is.
    """

    lang_code: str
    src_headword: str
    dst_headword: str
    kind: RelationKind
    anchor: str
    src_section: int = 0
    src_is_reconstructed: bool = False
    dst_is_reconstructed: bool = False

    def __post_init__(self) -> None:
        """Reject an uncited relation.

        Raises:
            ValueError: If anchor is empty.
        """
        if not self.anchor:
            msg = "SemanticRelation.anchor must be non-empty"
            raise ValueError(msg)

    @property
    def src(self) -> Term:
        """The entry's term, with the section it sits in."""
        return Term(
            self.lang_code,
            self.src_headword,
            self.src_section,
            self.src_is_reconstructed,
        )

    @property
    def dst(self) -> Term:
        """The listed word's term."""
        return Term(
            self.lang_code,
            self.dst_headword,
            is_reconstructed=self.dst_is_reconstructed,
        )


@dataclass(frozen=True, slots=True)
class SectionClaim:
    """A statement in one "Etymology N" section that a link can match.

    A section can declare an id ({{etymid}}, {{etymon|id=}},
    {{senseid}}), list a term under Descendants or Derived terms, or,
    as a Korean syllable, gloss a Hanja it is the reading of. Each tells
    the loader which section of this page a citing edge means, so the
    section is stated rather than guessed.

    Attributes:
        term: The page's term, with the section stating the claim.
        wiktionary_id: The id the section declares, or None.
        listed: The term the section lists, or None.
        reading: The Hanja the syllable section reads, or None.
    """

    term: Term
    wiktionary_id: str | None = None
    listed: Term | None = None
    reading: str | None = None

    def __post_init__(self) -> None:
        """Reject a claim with no section or not exactly one statement.

        Raises:
            ValueError: If the term's section is 0, or if the claim
                gives other than exactly one of an id, a listed term,
                and a reading.
        """
        if self.term.section == 0:
            msg = "SectionClaim needs a numbered section"
            raise ValueError(msg)
        statements = (self.wiktionary_id, self.listed, self.reading)
        if sum(statement is not None for statement in statements) != 1:
            msg = "SectionClaim states exactly one id, listed term, or reading"
            raise ValueError(msg)


type GraphItem = EtymEdge | Term | SectionClaim | SemanticRelation
