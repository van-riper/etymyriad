"""Build `EtymEdge` objects from an entry's etymology templates."""

from functools import partial
from typing import TYPE_CHECKING

from etymyriad.model import EtymEdge, RelType
from etymyriad.normalize.affix import (
    AFFIX_HYPHEN_SIDE,
    affix_base_piece,
    affix_dash_convention,
    affix_family_lang_and_offset,
    affix_family_pieces,
    affix_piece_count,
    confix_dash,
)
from etymyriad.normalize.forms import (
    edges_from_alt_of,
    edges_from_form_of,
    is_entirely_form_of,
)
from etymyriad.normalize.inline import inline_relations
from etymyriad.normalize.scripts.cjk import (
    edges_from_compounds_list,
    edges_from_hanja_form_of,
    edges_from_ja_compound,
    edges_from_ko_etym_native,
    edges_from_ko_etym_sino,
    edges_from_vi_etym_sino,
    with_ltc_l_term,
)
from etymyriad.normalize.scripts.roots import (
    PARENTHESIZED_ROOT_ID,
    ROOT_BOX_LANGUAGES,
    edges_from_root_box,
    edges_from_root_categories,
)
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
    inline_id,
    lang_and_term,
    referenced_terms,
    split_lang_codes,
    term_of_entry,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from etymyriad.normalize.wiktextract import (
        WiktextractEntry,
    )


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
        if match := PARENTHESIZED_ROOT_ID.fullmatch(raw_term):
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
        "lang:" prefix (see `lang_and_term`), or else its "langN"
        argument, overrides the language shared by the rest of the
        template's pieces.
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
        piece_lang, term = lang_and_term(
            raw_term, args.get(f"lang{piece}") or lang_code
        )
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


def names_no_language(entry: WiktextractEntry) -> Iterator[str]:
    """Yield each template name whose builder drops it for naming no language.

    Mirrors the early returns of the directional, root, mention,
    single-source, and affix-family builders.

    Args:
        entry: A decoded Wiktextract entry.

    Yields:
        The template's name, once per such template.
    """
    if is_entirely_form_of(entry.senses):
        return
    for template in entry.etymology_templates:
        name = TEMPLATE_NAME_ALIASES.get(template.name, template.name)
        args = template.args
        rule = TEMPLATE_RULES.get(name)
        if name == "root" or (rule and rule.shape is TemplateShape.DIRECTIONAL):
            language = args.get("2", "")
        elif rule and rule.shape in {
            TemplateShape.MENTION,
            TemplateShape.SINGLE_SOURCE,
        }:
            language = args.get("1", "")
        elif rule and rule.shape is TemplateShape.AFFIX_FAMILY:
            language, _ = affix_family_lang_and_offset(
                name, args, entry.lang_code
            )
        else:
            continue
        if not language:
            yield template.name


type _TemplateBuilder = Callable[
    [dict[str, str], TemplateContext], Iterator[EtymEdge]
]

# Templates with a builder of their own, rather than a generic shape.
_BUILDERS: dict[str, _TemplateBuilder] = {
    "etymon": _edges_from_etymon,
    "ety": _edges_from_etymon,
    "root": _edges_from_root,
    "ja-compound": edges_from_ja_compound,
    "ko-etym-sino": edges_from_ko_etym_sino,
    "ko-etym-native": edges_from_ko_etym_native,
    "vi-etym-sino": edges_from_vi_etym_sino,
    **{
        name: partial(edges_from_root_box, lang_code)
        for name, lang_code in ROOT_BOX_LANGUAGES.items()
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
    if is_entirely_form_of(entry.senses):
        yield from edges_from_form_of(entry, dst)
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
                args = with_ltc_l_term(args, following)
            builder = _SHAPE_BUILDERS[rule.shape]
            yield from builder(args, rule.rel_type, context)

    yield from edges_from_root_categories(entry, dst)
    yield from edges_from_form_of(entry, dst)
    yield from edges_from_hanja_form_of(entry, dst)
    yield from edges_from_alt_of(entry, dst)
    yield from edges_from_compounds_list(entry, dst)
