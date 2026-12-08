"""Rules for words written in Chinese characters and their readings.

Japanese, Korean, and Vietnamese pages link a word to the characters it
is written with, and a Hanja or Chinese character page links itself to
the words it spells or is part of. Each rule here applies to one of
these languages only.
"""

import re
from dataclasses import replace
from typing import TYPE_CHECKING

from etymyriad.model import EtymEdge, RelType
from etymyriad.normalize.scripts.korean_works import KOREAN_WORK_LANGUAGES
from etymyriad.normalize.terms import (
    TermKey,
    has_term,
    inline_id,
    length_folded,
    referenced_term,
    referenced_terms,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from etymyriad.model import Term
    from etymyriad.normalize.templates import TemplateContext
    from etymyriad.normalize.wiktextract import (
        WiktextractEntry,
        WiktextractSense,
        WiktextractTemplate,
    )

# The one language whose characters' Derived terms lists are Compounds
# lists, each item a word written with the character.
COMPOUNDS_LIST_LANGUAGE = "zh"

# The sense tag Wiktextract gives a "hanja form of" sense.
_HANJA_TAG = "hanja"


def is_hanja_sense(sense: WiktextractSense) -> bool:
    """Tell whether a sense names the Hangul word a Hanja spells.

    Returns:
        True for a form-of sense tagged hanja.
    """
    return sense.is_form_of and _HANJA_TAG in sense.tags


def with_ltc_l_term(
    args: dict[str, str], following: list[WiktextractTemplate]
) -> dict[str, str]:
    """Fill a "-" Middle Chinese term from the {{ltc-l}} right after it.

    Hanja, kanji and Sino-Vietnamese pages write {{der|ko|ltc|-}} and
    name the character in a separate {{ltc-l|日}}. Its "id" picks a
    reading rather than a sense, so only the term carries over.

    Args:
        args: A directional template's raw argument mapping.
        following: The templates after it on the entry.

    Returns:
        `args` with the ltc-l's term as args["3"], or `args` unchanged
        when the ancestor is not ltc, names its own term, or no ltc-l
        follows.
    """
    term = args.get("3") or args.get("4", "")
    if args.get("2") != "ltc" or has_term(term):
        return args
    if not following or following[0].name != "ltc-l":
        return args
    return {**args, "3": following[0].args.get("1", "")}


def _ja_link_target(lemma: str, reading: str, linkto: str) -> str:
    """Return the page Wiktionary's Module:ja-link links a term to.

    Args:
        lemma: The term as written, with "%" splitting its ruby.
        reading: The term's kana reading, or "" when it has none.
        linkto: An explicit target that replaces the lemma, or "".

    Returns:
        The linked page, without any "#section" fragment. Without a
        reading, the module also drops the "^", "-" and "." marks that
        only shape the romanization.
    """
    if linkto:
        return linkto.partition("#")[0]
    if reading:
        return re.sub(r"[ %]", "", lemma)
    return re.sub(r"[ %^.-]", "", lemma)


def edges_from_ja_compound(
    args: dict[str, str], context: TemplateContext
) -> Iterator[EtymEdge]:
    """Build the edges a {{ja-compound}} (or {{ja-com}}) template asserts.

    Piece N's term is args[2N - 1] and its reading args[2N]. "linktoN"
    overrides piece N's link target, and a bare "linkto" is piece 1's.

    Args:
        args: The template's raw argument mapping.
        context: What every edge of the call shares.

    Yields:
        One Japanese compound edge per linked piece, carrying its
        1-based piece order. A piece whose link is turned off ("-") or
        points at Wikipedia ("w:") yields none.
    """
    positions = [int(key) for key in args if key.isdigit()]
    piece_count = (max(positions, default=0) + 1) // 2
    for piece in range(1, piece_count + 1):
        lemma = args.get(str(2 * piece - 1), "")
        linkto = args.get(f"linkto{piece}") or (
            args.get("linkto", "") if piece == 1 else ""
        )
        reading = args.get(str(2 * piece), "")
        target = _ja_link_target(lemma, reading, linkto)
        if target.startswith("w:"):
            continue
        for src in referenced_terms("ja", target):
            yield EtymEdge(
                src=src,
                dst=context.dst,
                rel_type=RelType.COMPOUND,
                anchor=context.anchor,
                piece_order=piece,
            )


def _edges_from_sino_pieces(
    lang_code: str, args: dict[str, str], context: TemplateContext
) -> Iterator[EtymEdge]:
    """Build the edges a Sino-Korean or Sino-Vietnamese template asserts.

    Piece N sits at args[2N - 1] and its gloss at args[2N]. A piece
    written "한국(韓國)" links its Hangul, and a leading "^" only
    capitalizes the romanization.

    Args:
        lang_code: The language the template links its pieces in.
        args: The template's raw argument mapping.
        context: What every edge of the call shares.

    Yields:
        One compound edge per piece, carrying its 1-based piece order.
        A single piece yields none: it is the word's own spelling in
        Hanja or chữ Hán, not an ancestor.
    """
    pieces = [
        (order, piece)
        for order, piece in enumerate(
            (args.get(str(position), "") for position in range(1, 10, 2)),
            start=1,
        )
        if has_term(piece)
    ]
    if len(pieces) < 2:
        return
    for order, piece in pieces:
        target = piece.removeprefix("^").partition("(")[0].strip()
        for src in referenced_terms(lang_code, target):
            yield EtymEdge(
                src=src,
                dst=context.dst,
                rel_type=RelType.COMPOUND,
                anchor=context.anchor,
                piece_order=order,
            )


def edges_from_ko_etym_sino(
    args: dict[str, str], context: TemplateContext
) -> Iterator[EtymEdge]:
    """Build the edges a {{ko-etym-sino}} (or {{ko-etym-Sino}}) asserts.

    Yields:
        One Korean compound edge per Hanja piece.
    """
    yield from _edges_from_sino_pieces("ko", args, context)


def _korean_attestation_language(args: dict[str, str]) -> str | None:
    """Pick the language a {{ko-etym-native}} form is written in.

    A listed work fixes it. Otherwise the year does: before 1300 is Late
    Old Korean, before 1598 Middle Korean, later Early Modern Korean,
    and a year that is not a plain number counts as Middle Korean.

    Returns:
        The form's language code, or None for an unlisted work with no
        year, which the template rejects with an error.
    """
    work = args.get("1", "")
    if work in KOREAN_WORK_LANGUAGES:
        return KOREAN_WORK_LANGUAGES[work]
    year = args.get("year") or args.get("4", "")
    if not year:
        return None
    if not re.fullmatch(r"[0-9]+", year):
        return "okm"
    if int(year) < 1300:
        return "oko-lat"
    return "okm" if int(year) < 1598 else "ko-ear"


def edges_from_ko_etym_native(
    args: dict[str, str], context: TemplateContext
) -> Iterator[EtymEdge]:
    """Build the edge a {{ko-etym-native}} asserts.

    The template renders its form as {{inh|ko|<language>|<form>}}, the
    language set by the work the form is first attested in. With no
    form it states only a native origin.

    Yields:
        One inherited edge from the attested form, if the call names one.
    """
    form = args.get("form") or args.get("2", "")
    if not has_term(form):
        return
    language = _korean_attestation_language(args)
    if language is None:
        return
    for src in referenced_terms(language, form):
        yield EtymEdge(
            src=src,
            dst=context.dst,
            rel_type=RelType.INHERITED,
            anchor=context.anchor,
            src_wiktionary_id=inline_id(form),
        )


def edges_from_vi_etym_sino(
    args: dict[str, str], context: TemplateContext
) -> Iterator[EtymEdge]:
    """Build the edges a {{vi-etym-sino}} template asserts.

    With hv=, nat= or preMC= set, the template expands to
    {{der|vi|zh|<arg 1>}}, and arg 3 is only the Sino-Vietnamese
    reading of that Chinese term.

    Yields:
        One edge derived from the Chinese term in that mode, else one
        Vietnamese compound edge per chữ Hán piece.
    """
    if not any(args.get(mode) for mode in ("hv", "nat", "preMC")):
        yield from _edges_from_sino_pieces("vi", args, context)
        return
    for src in referenced_terms("zh", args.get("1", "")):
        yield EtymEdge(
            src=src,
            dst=context.dst,
            rel_type=RelType.DERIVED,
            anchor=context.anchor,
        )


# Hanja rule copy; the others: hanja_readings, load/merge.py, anchor_on_src.
def edges_from_hanja_form_of(
    entry: WiktextractEntry, src: Term
) -> Iterator[EtymEdge]:
    """Yield an edge from a Hanja page to each Hangul word it spells.

    For example, ko "一" is a "hanja form of 일". The Hanja is the parent,
    since a Sino-Korean word reaches Korean through its Hanja, but only
    the Hanja page states the link, so it is cited there. A slash joins
    readings that differ by the initial sound law ("룡/용").

    Args:
        entry: A decoded Wiktextract entry.
        src: The entry's own term (the Hanja side).

    Yields:
        One alt_form edge per Hangul reading each Hanja sense names.
    """
    for index, sense in enumerate(entry.senses):
        if not is_hanja_sense(sense):
            continue
        for reading in sense.form_of[0].word.split("/"):
            if not has_term(reading) or any(char.isspace() for char in reading):
                continue
            yield EtymEdge(
                src=src,
                dst=referenced_term(src.lang_code, reading),
                rel_type=RelType.ALT_FORM,
                anchor=f"senses:{index}:form_of",
                anchor_on_src=True,
            )


def edges_from_compounds_list(
    entry: WiktextractEntry, src: Term
) -> Iterator[EtymEdge]:
    """Yield an edge from a zh character to each word its list names.

    For example, zh "火" lists 一團火, 一团火, 一天火, and more under
    Compounds. Each word is written with the character, so the
    character is its parent, but the list gives neither the word's
    other pieces nor the character's position in it. Only the
    character page states the link, so it is cited there. normalize()
    drops a word with no entry, not here.

    Args:
        entry: A decoded Wiktextract entry.
        src: The entry's own term (the character side).

    Yields:
        One contains edge per word a single zh character lists.
    """
    if src.lang_code != COMPOUNDS_LIST_LANGUAGE or len(src.headword) != 1:
        return
    for index, listed in enumerate(entry.derived):
        if not has_term(listed.word):
            continue
        yield EtymEdge(
            src=src,
            dst=referenced_term(src.lang_code, listed.word),
            rel_type=RelType.CONTAINS,
            anchor=f"derived:{index}",
            anchor_on_src=True,
        )


# Hanja rule copy; see edges_from_hanja_form_of for the others.
def hanja_readings(entry: WiktextractEntry) -> Iterator[str]:
    """Yield each Hanja a Korean syllable section glosses.

    A syllable's sense glosses one Hanja it is the reading of, as
    "麻: hemp; sesame" or a bare "瑪", after the rendered reading table
    Wiktextract puts first.

    Yields:
        Each single-character gloss prefix, in sense order.
    """
    if entry.lang_code != "ko" or entry.pos != "syllable":
        return
    for sense in entry.senses:
        if not sense.glosses:
            continue
        hanja = sense.glosses[-1].split(":", 1)[0].strip()
        # A gloss that is only the table header names no Hanja.
        if len(hanja) == 1:
            yield hanja


def redirect_end(
    term: Term, pages: set[TermKey], redirects: dict[TermKey, str]
) -> Term:
    """Follow soft redirects from a term to the page they end on.

    A simplified spelling can point at a traditional variant that
    redirects again (zh 月蚀 to 月蝕 to 月食).

    Args:
        term: A term whose page may be a soft redirect.
        pages: Every entry's own term key in the stream,
            length-folded.
        redirects: The one page each zh soft-redirect page names.

    Returns:
        The term moved onto the last page in the chain that exists;
        the term itself when the chain loops.
    """
    visited = {term.headword}
    headword = term.headword
    while target := redirects.get((term.lang_code, headword)):
        if target in visited:
            return term
        if length_folded((term.lang_code, target)) not in pages:
            break
        visited.add(target)
        headword = target
    return replace(term, headword=headword)


def listed_compounds(
    candidates: Iterable[EtymEdge],
    pages: set[TermKey],
    redirects: dict[TermKey, str],
    cited: set[tuple[TermKey, TermKey]],
) -> Iterator[EtymEdge]:
    """Yield each Compounds list edge to a word with an entry, once.

    A simplified spelling's page is a soft redirect to its traditional
    one, so a list's Hant/Hans pair folds into one edge to the
    traditional word.

    Args:
        candidates: Contains edges in stream order.
        pages: Every entry's own term key in the stream,
            length-folded.
        redirects: The one page each zh soft-redirect page names.
        cited: The (src, dst) keys of every zh edge another relation
            states.

    Yields:
        Each candidate whose word has an entry, its dst moved onto the
        page its redirects end on, unless another edge already links
        the character to the word or the same section already lists it.
    """
    linked: set[tuple[TermKey, int, TermKey]] = set()
    for candidate in candidates:
        dst = candidate.dst
        if length_folded(dst.key) not in pages:
            continue
        dst = redirect_end(dst, pages, redirects)
        link = (candidate.src.key, candidate.src.section, dst.key)
        if (candidate.src.key, dst.key) in cited or link in linked:
            continue
        linked.add(link)
        yield replace(candidate, dst=dst)
