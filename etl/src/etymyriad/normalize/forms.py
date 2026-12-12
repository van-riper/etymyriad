"""Build the links an entry's senses and word lists state.

Form-of and alt-of senses give edges; the Synonyms, Antonyms, Hypernyms,
Hyponyms, Meronyms, Holonyms, Related terms, and Coordinate terms lists
give semantic relations.
"""

import re
from typing import TYPE_CHECKING

from etymyriad.model import (
    EtymEdge,
    RelationKind,
    RelType,
    SemanticRelation,
    Term,
)
from etymyriad.normalize.scripts.cjk import is_hanja_sense
from etymyriad.normalize.terms import (
    has_term,
    referenced_term,
    term_of_entry,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from etymyriad.normalize.wiktextract import (
        WiktextractEntry,
        WiktextractRelatedWord,
        WiktextractSense,
    )


_GENDER_LABEL = r"(?:m|f|n|c|pf|impf|pl|du|anim|inan|pers|npers)"
# A g= label as rendered after the lemma: "m", "m inan", "impf or pf",
# "m or f by sense".
_TRAILING_GENDER_LABELS = re.compile(
    rf"(?: {_GENDER_LABEL})+(?: or(?: {_GENDER_LABEL})+)*(?: by sense)?$"
)


# Sense tags marking an alt_of record that names a shortened, symbolic or
# transliterated form rather than a spelling variant of the same word.
_ALT_FORM_BLOCKED_TAGS = frozenset({
    "abbreviation",
    "initialism",
    "acronym",
    "romanization",
    "symbol",
    "clipping",
    "ellipsis",
    "contraction",
})


def _is_inflection_sense(sense: WiktextractSense) -> bool:
    """True if a sense points at its lemma, not at a script form.

    A Hanja sense ("hanja form of 일") names the same word written in
    Hangul, so its page's own templates still describe the Hanja.

    Args:
        sense: One entry sense.

    Returns:
        True only for a form-of sense not tagged hanja.
    """
    return sense.is_form_of and not is_hanja_sense(sense)


def is_entirely_form_of(senses: list[WiktextractSense]) -> bool:
    """True if a page has no sense of its own, only forms of another.

    Some non-lemma pages (e.g. en "book" etymology 3, "simple past of
    bake") carry etymology_templates copied from their lemma's own
    page, describing the lemma's ancestry rather than this form's. A
    page like this gets its ancestry from the inflection edge to its
    lemma instead, never from its own templates.

    Args:
        senses: The entry's senses.

    Returns:
        True only when senses is non-empty and every sense is a form-of
        sense pointing at its lemma.
    """
    return bool(senses) and all(_is_inflection_sense(s) for s in senses)


def edges_from_form_of(
    entry: WiktextractEntry, dst: Term
) -> Iterator[EtymEdge]:
    """Yield an inflection candidate for each form-of sense.

    A form's page often carries no etymology templates at all (la
    "adamantem"), so its form-of sense is its only link. normalize()
    drops a candidate whose lemma has no page, not here. Wiktextract
    appends the template's gender or aspect label to the lemma (uk
    "реформува́ти impf or pf"), so that label is trimmed first.

    Args:
        entry: A decoded Wiktextract entry.
        dst: The entry's own term (the form side).

    Yields:
        One inflection edge per form-of sense naming a real headword
        (a multi-word form_of target, e.g. "diminutive suffix", is
        skipped as junk rather than a lemma).
    """
    for index, sense in enumerate(entry.senses):
        if not _is_inflection_sense(sense):
            continue
        term = _TRAILING_GENDER_LABELS.sub("", sense.form_of[0].word)
        if not has_term(term) or any(char.isspace() for char in term):
            continue
        src = referenced_term(dst.lang_code, term)
        anchor = f"senses:{index}:form_of"
        yield EtymEdge(
            src=src,
            dst=dst,
            rel_type=RelType.INFLECTION,
            anchor=anchor,
        )


def edges_from_alt_of(entry: WiktextractEntry, dst: Term) -> Iterator[EtymEdge]:
    """Yield an alternative-form edge for each spelling-variant sense.

    For example, en "pyr-" is an "Alternative form of pyro-". A sense
    with a blocked tag (e.g. an abbreviation) names a different word, not a
    spelling of this one, and is skipped.

    Args:
        entry: A decoded Wiktextract entry.
        dst: The entry's own term (the variant side).

    Yields:
        One alt_form edge per qualifying sense naming a real headword.
    """
    for index, sense in enumerate(entry.senses):
        if "alt-of" not in sense.tags or not sense.alt_of:
            continue
        if _ALT_FORM_BLOCKED_TAGS.intersection(sense.tags):
            continue
        term = sense.alt_of[0].word
        if not has_term(term) or any(char.isspace() for char in term):
            continue
        yield EtymEdge(
            src=referenced_term(dst.lang_code, term),
            dst=dst,
            rel_type=RelType.ALT_FORM,
            anchor=f"senses:{index}:alt_of",
        )


_RELATION_LISTS = (
    ("synonyms", RelationKind.SYNONYM),
    ("antonyms", RelationKind.ANTONYM),
    ("hypernyms", RelationKind.HYPERNYM),
    ("hyponyms", RelationKind.HYPONYM),
    ("meronyms", RelationKind.MERONYM),
    ("holonyms", RelationKind.HOLONYM),
    ("related", RelationKind.RELATED),
    ("coordinate_terms", RelationKind.COORDINATE_TERM),
)


def _relations_in_lists(
    holder: WiktextractEntry | WiktextractSense,
    anchor_prefix: str,
    page_term: Term,
) -> Iterator[SemanticRelation]:
    """Yield a relation for each listed word in a holder's relation lists."""
    for list_name, kind in _RELATION_LISTS:
        words: list[WiktextractRelatedWord] = getattr(holder, list_name)
        for index, item in enumerate(words):
            if not has_term(item.word):
                continue
            dst = referenced_term(page_term.lang_code, item.word)
            if dst.key == page_term.key:
                continue
            yield SemanticRelation(
                lang_code=page_term.lang_code,
                src_headword=page_term.headword,
                dst_headword=dst.headword,
                kind=kind,
                anchor=f"{anchor_prefix}{list_name}:{index}",
                src_section=page_term.section,
                src_is_reconstructed=page_term.is_reconstructed,
                dst_is_reconstructed=dst.is_reconstructed,
            )


def relations_from_entry(entry: WiktextractEntry) -> Iterator[SemanticRelation]:
    """Yield a semantic relation for each word an entry's lists name.

    The entry's own lists and each sense's lists both count. A listed
    word is a page of the entry's own language, so it takes that language.
    A word listed as a relation of itself is skipped.

    Args:
        entry: A decoded Wiktextract entry.

    Yields:
        One relation per listed word, anchored on its list and slot.
    """
    own = term_of_entry(entry)
    page_term = Term(
        own.lang_code, own.headword, own.section, own.is_reconstructed
    )
    yield from _relations_in_lists(entry, "", page_term)
    for index, sense in enumerate(entry.senses):
        yield from _relations_in_lists(sense, f"senses:{index}:", page_term)
