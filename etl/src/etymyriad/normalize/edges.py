"""Build `EtymEdge` objects from an entry's etymology templates."""

import re
from functools import partial
from typing import TYPE_CHECKING

from etymyriad.model import EtymEdge, RelType, Term
from etymyriad.normalize.affix import (
    AFFIX_HYPHEN_SIDE,
    affix_base_piece,
    affix_dash_convention,
    affix_family_lang_and_offset,
    affix_family_pieces,
    affix_piece_count,
    confix_dash,
)
from etymyriad.normalize.inline import inline_relations
from etymyriad.normalize.korean_works import KOREAN_WORK_LANGUAGES
from etymyriad.normalize.templates import (
    ETYMON_SUB_REL_TYPES,
    IGNORED_TEMPLATES,
    IMPLIED_LANGUAGE_TEMPLATES,
    PIECEWISE_REL_TYPES,
    TEMPLATE_NAME_ALIASES,
    TEMPLATE_RULES,
    ImpliedLanguageTemplate,
    TemplateContext,
    TemplateShape,
    etymon_groups,
    is_stringified_copy,
)
from etymyriad.normalize.terms import (
    has_term,
    inline_id,
    lang_and_term,
    referenced_term,
    referenced_terms,
    split_lang_codes,
    term_of_entry,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from etymyriad.normalize.wiktextract import (
        WiktextractEntry,
        WiktextractSense,
        WiktextractTemplate,
    )

# The sense tag Wiktextract gives a "hanja form of" sense.
_HANJA_TAG = "hanja"

# The one language whose characters' Derived terms lists are Compounds
# lists, each item a word written with the character.
COMPOUNDS_LIST_LANGUAGE = "zh"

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

# Semitic root boxes fix the roots' language, e.g. {{ar-rootbox|ش غ ل}}.
_ROOT_BOX_LANGUAGES: dict[str, str] = {
    "he-rootbox": "he",
    "aii-root": "aii",
    "ar-rootbox": "ar",
}

# A root box Wiktextract drops still leaves its category, e.g. "Arabic
# terms belonging to the root ش غ ل". Only languages whose categories
# name roots the way their root boxes do are read.
_ROOT_CATEGORY_PREFIXES: dict[str, str] = {
    lang_code: f"{language_name} terms belonging to the root "
    for lang_code, language_name in {
        "ar": "Arabic",
        "he": "Hebrew",
        "mt": "Maltese",
        "syc": "Classical Syriac",
        "sa": "Sanskrit",
        "nv": "Navajo",
    }.items()
}

# A root with an id names it in parentheses, e.g. "वृ (cover)".
_PARENTHESIZED_ROOT_ID = re.compile(r"(?P<root>.+) \((?P<id>[^()]+)\)")


def _edges_from_inline_chain(
    raw_term: str,
    default_lang: str,
    context: TemplateContext,
) -> Iterator[EtymEdge]:
    """Build the edges an <ety:...> chain inside a term argument states.

    Args:
        raw_term: The term argument, possibly carrying inline chains.
        default_lang: The language of an unprefixed term.
        context: The descendant term and anchor of the template that
            holds the chain; the anchor cites every hop, since that
            page is the one that states them.

    Yields:
        One edge per hop whose keyword has a relation type, ancestor to
        descendant.
    """
    for relation in inline_relations(raw_term, default_lang):
        rel_type = ETYMON_SUB_REL_TYPES.get(relation.keyword)
        if rel_type is None:
            continue
        is_piece = rel_type in PIECEWISE_REL_TYPES
        srcs = referenced_terms(relation.src_lang, relation.src_term)
        dsts = referenced_terms(relation.dst_lang, relation.dst_term)
        for dst in dsts:
            for src in srcs:
                yield EtymEdge(
                    src=src,
                    dst=dst,
                    rel_type=rel_type,
                    anchor=context.anchor,
                    piece_order=relation.piece_order if is_piece else None,
                )


def _edges_from_etymon(
    args: dict[str, str], context: TemplateContext
) -> Iterator[EtymEdge]:
    """Build the edge(s) a {{etymon}} (or {{ety}}) template describes.

    Args:
        args: The template's raw argument mapping.
        context: The descendant term and anchor shared by every edge
            this template produces.

    Yields:
        One edge per term under each relation code that has a relation
        type, plus the edges any term's inline chain states. Several
        terms under a piecewise relation (e.g. ":af", ":blend") carry a
        1-based piece_order; a lone term, or one of several sources
        under any other relation, carries none. Nothing for a
        stringified copy (see `is_stringified_copy`).
    """
    entry_lang = context.dst.lang_code
    if is_stringified_copy(args):
        return
    for rel_code, raw_terms in etymon_groups(args):
        rel_type = ETYMON_SUB_REL_TYPES.get(rel_code)
        if rel_type is None:
            continue
        is_pieces = len(raw_terms) > 1 and rel_type in PIECEWISE_REL_TYPES
        for piece, raw_term in enumerate(raw_terms, start=1):
            ancestor_lang, term = lang_and_term(raw_term, entry_lang)
            for src in referenced_terms(ancestor_lang, term):
                yield EtymEdge(
                    src=src,
                    dst=context.dst,
                    rel_type=rel_type,
                    anchor=context.anchor,
                    piece_order=piece if is_pieces else None,
                    src_wiktionary_id=inline_id(raw_term),
                )
            yield from _edges_from_inline_chain(raw_term, entry_lang, context)


def _edges_from_directional(
    args: dict[str, str],
    rel_type: RelType,
    context: TemplateContext,
) -> Iterator[EtymEdge]:
    """Build the edge(s) a directional template (e.g. {{inh}}) asserts.

    args["2"] is the ancestor's language, occasionally a comma-joined list
    (Wiktionary's convention for "the same term is a cognate borrowing shared
    by each language") rather than one language code.

    Args:
        args: The template's raw argument mapping.
        rel_type: The relation type the template asserts.
        context: What every edge of the call shares.

    Yields:
        One edge per language in args["2"] and alternant of the term.
    """
    ancestor_lang = args.get("2", "")
    term = args.get("3") or args.get("4", "")
    if not ancestor_lang:
        return

    wiktionary_id = inline_id(term) or args.get("id") or None
    for lang in split_lang_codes(ancestor_lang):
        for src in referenced_terms(lang, term):
            yield EtymEdge(
                src=src,
                dst=context.dst,
                rel_type=rel_type,
                anchor=context.anchor,
                src_wiktionary_id=wiktionary_id,
            )


def _with_ltc_l_term(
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


def _edges_from_root(
    args: dict[str, str], context: TemplateContext
) -> Iterator[EtymEdge]:
    """Build the edges a {{root}} template asserts.

    Unlike the directional templates, {{root}} lists one root per
    positional arg from args["3"] on, e.g. {{root|en|ine-pro|*werh₁-|*dʰeh₁-}}
    on "word". Root N's sense id is "idN"; a bare "id" is the first's.
    A root may instead carry its id in parentheses, e.g. "कृ (do)".

    Args:
        args: The template's raw argument mapping.
        context: What every edge of the call shares.

    Yields:
        One edge per listed root.
    """
    ancestor_lang = args.get("2", "")
    if not ancestor_lang:
        return

    root_number = 1
    while str(root_number + 2) in args:
        raw_term = args[str(root_number + 2)]
        parenthesized_id = None
        if match := _PARENTHESIZED_ROOT_ID.fullmatch(raw_term):
            raw_term, parenthesized_id = match["root"], match["id"]
        wiktionary_id = (
            inline_id(raw_term)
            or args.get(f"id{root_number}")
            or (args.get("id") if root_number == 1 else None)
            or parenthesized_id
        )
        for src in referenced_terms(ancestor_lang, raw_term):
            yield EtymEdge(
                src=src,
                dst=context.dst,
                rel_type=RelType.ROOT,
                anchor=context.anchor,
                src_wiktionary_id=wiktionary_id,
            )
        root_number += 1


def _edges_from_mention(
    args: dict[str, str], rel_type: RelType, context: TemplateContext
) -> Iterator[EtymEdge]:
    """Build the edges a mention template (e.g. {{m}}) asserts.

    Args:
        args: The template's raw argument mapping.
        rel_type: The relation the template asserts.
        context: What every edge of the call shares.

    Yields:
        One edge per alternant of the mentioned term.
    """
    lang_code = args.get("1", "")
    if not lang_code:
        return
    raw_term = args.get("3") or args.get("2", "")
    for src in referenced_terms(lang_code, raw_term):
        yield EtymEdge(
            src=src,
            dst=context.dst,
            rel_type=rel_type,
            anchor=context.anchor,
        )


def _edges_from_single_source(
    args: dict[str, str],
    rel_type: RelType,
    context: TemplateContext,
) -> Iterator[EtymEdge]:
    """Build the edges a single-source template (e.g. {{clipping}}) asserts.

    The source is args["2"], or args["3"] when args["2"] is left empty
    (e.g. {{nom|la||oblātus}}). A comma-separated source lists
    alternatives, e.g. {{clip|en|advertise,advertisement}}.

    Args:
        args: The template's raw argument mapping.
        rel_type: The relation type the template asserts.
        context: What every edge of the call shares.

    Yields:
        One edge per named source, or none if it names no term.
    """
    lang_code = args.get("1", "")
    raw_terms = args.get("2") or args.get("3", "")
    if not lang_code:
        return
    for raw_term in raw_terms.split(","):
        for src in referenced_terms(lang_code, raw_term.strip()):
            yield EtymEdge(
                src=src,
                dst=context.dst,
                rel_type=rel_type,
                anchor=context.anchor,
            )


def _edges_from_implied_language(
    args: dict[str, str],
    implied: ImpliedLanguageTemplate,
    context: TemplateContext,
) -> Iterator[EtymEdge]:
    """Build the edge a language-specific template (e.g. {{sa-root}}) asserts.

    Args:
        args: The template's raw argument mapping.
        implied: The template's fixed language, term slot, and relation.
        context: What every edge of the call shares.

    Yields:
        One edge from the named source, or none if it names no term.
    """
    raw_term = args.get(implied.term_arg, "")
    for src in referenced_terms(implied.lang_code, raw_term):
        yield EtymEdge(
            src=src,
            dst=context.dst,
            rel_type=implied.rel_type,
            anchor=context.anchor,
        )


def _edges_from_affix_family(
    args: dict[str, str],
    rel_type: RelType,
    context: TemplateContext,
) -> Iterator[EtymEdge]:
    """Build the edge(s) an affix-family template (e.g. {{suffix}}) asserts.

    Args:
        args: The template's raw argument mapping.
        rel_type: The relation the template asserts.
        context: What every edge of the call shares.

    Yields:
        One edge per morpheme piece the template names. A piece's own
        "lang:" prefix (see `lang_and_term`) overrides the language
        shared by the rest of the template's pieces.
    """
    name = context.name
    lang_code, offset = affix_family_lang_and_offset(
        name, args, context.dst.lang_code
    )
    if not lang_code:
        return

    convention = affix_dash_convention(name, args)
    side = AFFIX_HYPHEN_SIDE.get(convention)
    piece_count = affix_piece_count(args, offset)
    base_piece = affix_base_piece(convention, piece_count)

    for piece, raw_term in affix_family_pieces(args, offset):
        if convention == "confix":
            dash = confix_dash(piece, piece_count)
        else:
            dash = side if piece != base_piece else None
        piece_lang, term = lang_and_term(raw_term, lang_code)
        wiktionary_id = inline_id(raw_term) or args.get(f"id{piece}") or None
        for src in referenced_terms(piece_lang, term, dash):
            yield EtymEdge(
                src=src,
                dst=context.dst,
                rel_type=rel_type,
                anchor=context.anchor,
                piece_order=piece,
                src_wiktionary_id=wiktionary_id,
            )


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


def _edges_from_ja_compound(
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
        if not has_term(lemma):
            continue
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


def _edges_from_ko_etym_sino(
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


def _edges_from_ko_etym_native(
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
    yield from _edges_from_directional(
        {"2": language, "3": form}, RelType.INHERITED, context
    )


def _edges_from_vi_etym_sino(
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


def _edges_from_root_box(
    lang_code: str, args: dict[str, str], context: TemplateContext
) -> Iterator[EtymEdge]:
    """Build the edges a Semitic root box asserts.

    The box lists one root per positional arg and skips an empty one,
    e.g. {{he-rootbox|ג־ב־ר|א־ל}} on "גבריאל". Its sense= is the id of
    every root link.

    Args:
        lang_code: The roots' language, fixed by the template.
        args: The template's raw argument mapping.
        context: What every edge of the call shares.

    Yields:
        One root edge per listed root.
    """
    roots = sorted(
        (int(key), value) for key, value in args.items() if key.isdigit()
    )
    for _, raw_term in roots:
        for src in referenced_terms(lang_code, raw_term):
            yield EtymEdge(
                src=src,
                dst=context.dst,
                rel_type=RelType.ROOT,
                anchor=context.anchor,
                src_wiktionary_id=args.get("sense") or None,
            )


def _edges_from_root_categories(
    entry: WiktextractEntry, dst: Term
) -> Iterator[EtymEdge]:
    """Build a root edge from each root category in the entry's language.

    Wiktextract drops a root box placed above the Etymology heading,
    template and all, but the box's category survives on pages where
    nothing resets it. A category of another language (South Levantine
    Arabic on an Arabic page) names that language's root, not this one.

    Args:
        entry: A decoded Wiktextract entry.
        dst: The entry's own term.

    Yields:
        One root edge per root category, anchored where it sits and
        carrying the id the category gives its root.
    """
    prefix = _ROOT_CATEGORY_PREFIXES.get(entry.lang_code)
    if prefix is None:
        return

    located = [
        (f"categories:{index}", category)
        for index, category in enumerate(entry.categories)
    ] + [
        (f"senses:{sense_index}:categories:{index}", category)
        for sense_index, sense in enumerate(entry.senses)
        for index, category in enumerate(sense.categories)
    ]
    for anchor, category in located:
        if not category.startswith(prefix):
            continue
        root = category.removeprefix(prefix)
        wiktionary_id = None
        if match := _PARENTHESIZED_ROOT_ID.fullmatch(root):
            root, wiktionary_id = match["root"], match["id"]
        for src in referenced_terms(entry.lang_code, root):
            yield EtymEdge(
                src=src,
                dst=dst,
                rel_type=RelType.ROOT,
                anchor=anchor,
                src_wiktionary_id=wiktionary_id,
            )


_GENDER_LABEL = r"(?:m|f|n|c|pf|impf|pl|du|anim|inan|pers|npers)"
# A g= label as rendered after the lemma: "m", "m inan", "impf or pf",
# "m or f by sense".
_TRAILING_GENDER_LABELS = re.compile(
    rf"(?: {_GENDER_LABEL})+(?: or(?: {_GENDER_LABEL})+)*(?: by sense)?$"
)


def _edges_from_form_of(
    entry: WiktextractEntry, dst: Term
) -> Iterator[EtymEdge]:
    """Yield an inflection candidate for each form-of sense.

    Real record: la "adamantem" (accusative of "adamās") carries no
    etymology_templates at all; its only signal is a form-of sense.
    normalize() drops a candidate whose lemma has no page, not here;
    this yields unconditionally per sense. Wiktextract appends the
    template's gender or aspect label to the lemma (uk "реформува́ти
    impf or pf"), so that label is trimmed first.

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


def _edges_from_hanja_form_of(
    entry: WiktextractEntry, src: Term
) -> Iterator[EtymEdge]:
    """Yield an edge from a Hanja page to each Hangul word it spells.

    Real record: ko "一", "hanja form of 일". The Hanja is the parent,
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
        if not _is_form_of_sense(sense) or _HANJA_TAG not in sense.tags:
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


def _edges_from_compounds_list(
    entry: WiktextractEntry, src: Term
) -> Iterator[EtymEdge]:
    """Yield an edge from a zh character to each word its list names.

    Real record: zh "火" lists 一團火, 一团火, 一天火, ... under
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


def _edges_from_alt_of(
    entry: WiktextractEntry, dst: Term
) -> Iterator[EtymEdge]:
    """Yield an alternative-form edge for each spelling-variant sense.

    Real record: en "pyr-", "Alternative form of pyro-". A sense with a
    blocked tag (e.g. an abbreviation) names a different word, not a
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


def _is_form_of_sense(sense: WiktextractSense) -> bool:
    """True if a sense points at a lemma rather than describing one.

    Args:
        sense: One entry sense.

    Returns:
        True only when the sense is tagged form-of and names a target.
    """
    return "form-of" in sense.tags and bool(sense.form_of)


def _is_inflection_sense(sense: WiktextractSense) -> bool:
    """True if a sense points at its lemma, not at a script form.

    A Hanja sense ("hanja form of 일") names the same word written in
    Hangul, so its page's own templates still describe the Hanja.

    Args:
        sense: One entry sense.

    Returns:
        True only for a form-of sense not tagged hanja.
    """
    return _is_form_of_sense(sense) and _HANJA_TAG not in sense.tags


def _is_entirely_form_of(senses: list[WiktextractSense]) -> bool:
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


def unmapped_relation_names(entry: WiktextractEntry) -> Iterator[str]:
    """Yield each template name or etymon code with no mapping or ignore.

    Args:
        entry: A decoded Wiktextract entry.

    Yields:
        Each such template name, and each such {{etymon}} code as
        "etymon:<code>", once per use.
    """
    for template in entry.etymology_templates:
        name = template.name
        if name not in {"etymon", "ety"}:
            if name not in MAPPED_TEMPLATES | IGNORED_TEMPLATES:
                yield name
            continue
        args = template.args
        if is_stringified_copy(args):
            continue
        codes = [code for code, _ in etymon_groups(args)]
        for value in args.values():
            if "<ety:" in value:
                relations = inline_relations(value, entry.lang_code)
                codes.extend(relation.keyword for relation in relations)
        for code in codes:
            if code not in ETYMON_SUB_REL_TYPES:
                yield f"etymon:{code}"


type _TemplateBuilder = Callable[
    [dict[str, str], TemplateContext], Iterator[EtymEdge]
]

# Templates with a builder of their own, rather than a generic shape.
_BUILDERS: dict[str, _TemplateBuilder] = {
    "etymon": _edges_from_etymon,
    "ety": _edges_from_etymon,
    "root": _edges_from_root,
    "ja-compound": _edges_from_ja_compound,
    "ko-etym-sino": _edges_from_ko_etym_sino,
    "ko-etym-native": _edges_from_ko_etym_native,
    "vi-etym-sino": _edges_from_vi_etym_sino,
    **{
        name: partial(_edges_from_root_box, lang_code)
        for name, lang_code in _ROOT_BOX_LANGUAGES.items()
    },
}

_SHAPE_BUILDERS: dict[
    TemplateShape,
    Callable[[dict[str, str], RelType, TemplateContext], Iterator[EtymEdge]],
] = {
    TemplateShape.DIRECTIONAL: _edges_from_directional,
    TemplateShape.AFFIX_FAMILY: _edges_from_affix_family,
    TemplateShape.MENTION: _edges_from_mention,
    TemplateShape.SINGLE_SOURCE: _edges_from_single_source,
}

MAPPED_TEMPLATES = frozenset(
    TEMPLATE_RULES.keys()
    | _BUILDERS.keys()
    | IMPLIED_LANGUAGE_TEMPLATES.keys()
    | TEMPLATE_NAME_ALIASES.keys()
)


def edges_from_entry(entry: WiktextractEntry) -> Iterator[EtymEdge]:
    """Extract edges from one entry's etymology templates.

    Args:
        entry: A decoded Wiktextract entry.

    Yields:
        The etymology edges the entry's templates produce, plus any
        inflection candidates its senses' form_of pointers describe, the
        edges a Hanja page's senses give it to its Hangul words, any
        alternative-form edges its alt_of pointers describe, and the
        candidate edges a zh character's Compounds list gives it.
        A page whose senses are entirely form-of yields no template
        edges, only the inflection edge(s) to its lemma.
    """
    dst = term_of_entry(entry)
    if _is_entirely_form_of(entry.senses):
        yield from _edges_from_form_of(entry, dst)
        return

    for index, template in enumerate(entry.etymology_templates):
        name = TEMPLATE_NAME_ALIASES.get(template.name, template.name)
        anchor = f"etymology_templates:{index}:{template.name}"
        context = TemplateContext(dst, anchor, name)
        args = template.args
        if name in _BUILDERS:
            yield from _BUILDERS[name](args, context)
        elif name in IMPLIED_LANGUAGE_TEMPLATES:
            implied = IMPLIED_LANGUAGE_TEMPLATES[name]
            yield from _edges_from_implied_language(args, implied, context)
        elif (rule := TEMPLATE_RULES.get(name)) is not None:
            if rule.shape is TemplateShape.DIRECTIONAL:
                following = entry.etymology_templates[index + 1 :]
                args = _with_ltc_l_term(args, following)
            builder = _SHAPE_BUILDERS[rule.shape]
            yield from builder(args, rule.rel_type, context)

    yield from _edges_from_root_categories(entry, dst)
    yield from _edges_from_form_of(entry, dst)
    yield from _edges_from_hanja_form_of(entry, dst)
    yield from _edges_from_alt_of(entry, dst)
    yield from _edges_from_compounds_list(entry, dst)
