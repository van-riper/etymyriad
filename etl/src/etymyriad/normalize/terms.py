"""Clean up the term strings templates carry and build `Term`s from them."""

import re
import unicodedata
from typing import TYPE_CHECKING

from etymyriad.languages import (
    SHORTHAND_ALIASES,
    is_reconstructed_code,
    split_variety,
)
from etymyriad.model import Sense, Term

if TYPE_CHECKING:
    from etymyriad.normalize.wiktextract import WiktextractEntry

# Wiktextract's own internal placeholder characters, used to protect
# link/nowiki spans mid-parse. They belong to the Supplementary Private Use
# Area-A block (U+F0000-FFFFD) and have no glyph by definition, so they must
# never survive into a stored headword/term.
_WIKTEXTRACT_MARKER_RE = re.compile(r"[\U000f0000-\U000ffffd]")

_ALT_ANNOTATION_RE = re.compile(r"<alt:([^<>]*)>")

_ID_ANNOTATION_RE = re.compile(r"<id:([^<>]*)>")


def strip_wiktextract_markers(raw: str) -> str:
    """Drop Wiktextract's internal PUA-A placeholder characters.

    Args:
        raw: A headword or term, possibly carrying leftover markers.

    Returns:
        `raw` with every such marker removed.
    """
    return _WIKTEXTRACT_MARKER_RE.sub("", raw)


def strip_star(raw: str, lang_code: str) -> tuple[str, bool]:
    """Strip a leading reconstruction star and flag reconstructed forms.

    Kaikki stores proto own-entries starless but references them with a
    leading "*"; stripping it unifies both onto one term node.

    Args:
        raw: A headword or term, possibly starred.
        lang_code: The term's Wiktionary language code.

    Returns:
        The unstarred form and whether it is reconstructed.
    """
    is_starred = raw.startswith("*")
    headword = raw[1:] if is_starred else raw
    return headword, is_starred or is_reconstructed_code(lang_code)


def strip_inline_annotation(raw: str) -> str:
    """Drop a trailing "<...>" annotation, e.g. "<id:away>" or "<unc>".

    Returns:
        The text before the first "<", without surrounding whitespace, or
        the whole string if there is none.
    """
    return raw.split("<", 1)[0].strip()


def inline_id(raw: str) -> str | None:
    """Return the id a "<id:...>" annotation gives a term, if any.

    Returns:
        The annotation's stripped text, or None when `raw` carries no
        non-empty id annotation.
    """
    match = _ID_ANNOTATION_RE.search(raw)
    return (match.group(1).strip() or None) if match else None


def has_term(raw: str) -> bool:
    """Whether a raw term argument names an actual attested term.

    Wiktionary editors write a literal "-" to assert a relation/language
    without naming a specific term (e.g. {{der|en|la|-}}). Wiktextract
    passes it through unchanged, so it must be treated the same as an
    absent argument. Left unhandled, every such template collapses onto
    one bogus "-" term node per language.

    Args:
        raw: A raw term argument.

    Returns:
        Whether `raw` names a real term.
    """
    return bool(raw.strip()) and raw != "-"


def add_affix_dash(headword: str, side: str) -> str:
    """Add a positionally-implied dash a bare affix morpheme is missing.

    {{suffix}}/{{suf}}/{{prefix}}/{{infix}} each glue one morpheme onto a
    fixed side of an exempt "base" piece, so Wiktionary's own rendering
    infers and adds the dash even when an editor writes the raw template
    arg bare (confirmed by Wiktextract's precomputed "expansion" field:
    {{suf|en|linguist|ic}} expands to "linguist + -ic" although the raw
    arg is bare "ic"). Leaving it unadded creates a bogus term node
    distinct from the real, dashed dictionary entry.

    Args:
        headword: The morpheme's headword, already destarred.
        side: "leading", "trailing", or "both".

    Returns:
        `headword` with the missing dash(es) added; a dash already
        present is left alone.
    """
    if side in {"leading", "both"} and not headword.startswith("-"):
        headword = f"-{headword}"
    if side in {"trailing", "both"} and not headword.endswith("-"):
        headword = f"{headword}-"
    return headword


# A plausible Wiktionary language code (e.g. "en", "gem-pro", "en-US"), not
# arbitrary text that happens to contain a colon: a parenthetical gloss
# ("Forum (plural: Foren)") or a wiki-interlink marker ("w:WikiWikiWeb", a
# cross-reference to an English Wikipedia article, not a language). No real
# Wiktionary language code is a single letter, which is what excludes "w".
_LANG_CODE_RE = re.compile(r"^[a-z][a-z0-9]+(-[A-Za-z0-9]+)*$")


def split_lang_prefix(stripped: str, default_lang: str) -> tuple[str, str]:
    """Split an unannotated term on its optional "lang:" prefix.

    Args:
        stripped: A term with its "<...>" annotation already removed.
        default_lang: The language to use when `stripped` has no prefix.

    Returns:
        The language code and the remaining term.
    """
    if ":" in stripped:
        lang_code, _, term = stripped.partition(":")
        if lang_code in SHORTHAND_ALIASES:
            return SHORTHAND_ALIASES[lang_code], term
        if _LANG_CODE_RE.match(lang_code):
            return lang_code, term
    return default_lang, stripped


def lang_and_term(raw: str, default_lang: str) -> tuple[str, str]:
    """Split a term that may carry an explicit "lang:" prefix.

    Strips any trailing "<...>" annotation first, since annotations (e.g.
    "<id:away>") themselves contain colons that would otherwise be mistaken
    for the lang/term separator. A colon is only treated as a lang/term
    separator when the text before it actually looks like a language code,
    or is one of Wiktionary's dotted Latin-period shorthands (e.g. "NL.",
    see `SHORTHAND_ALIASES`). Those start uppercase, so they fail
    `_LANG_CODE_RE` on purpose and need their own check. Otherwise the
    colon is just part of the term itself (e.g. "Forum (plural: Foren)", a
    parenthetical gloss), and splitting on it would manufacture a bogus
    ancestor language.

    A piece written only as "<alt:...>" has no term of its own, so its alt
    text is the term.

    Args:
        raw: A term, possibly annotated and/or lang-prefixed.
        default_lang: The language to use when `raw` carries no prefix.

    Returns:
        The ancestor's language code and its unannotated term.
    """
    lang_code, term = split_lang_prefix(
        strip_inline_annotation(raw), default_lang
    )
    if not term and (alt := _ALT_ANNOTATION_RE.search(raw)):
        term = alt.group(1)
    return lang_code, term


def split_lang_codes(raw: str) -> list[str]:
    """Split a possibly comma-joined language-code argument.

    Wiktionary templates sometimes give a directional relation's ancestor
    language as a comma-joined list (e.g. "pt-BR,de"), meaning the same term
    is asserted as a cognate borrowing shared by each language, not one
    language whose code happens to contain a comma.

    Args:
        raw: A template's raw language-code argument.

    Returns:
        Each non-empty, whitespace-stripped code, in order.
    """
    return [code.strip() for code in raw.split(",") if code.strip()]


_SOFT_REDIRECT_POS = "soft-redirect"


def term_of_entry(entry: WiktextractEntry) -> Term:
    """Build the term an entry describes (the descendant side).

    A soft-redirect entry (a zh or ja spelling whose page only points
    at another) has no sense of its own. It names its target only when
    the page points at exactly one.

    Args:
        entry: A decoded Wiktextract entry.

    Returns:
        The term the entry describes.
    """
    lang_code, _ = split_variety(entry.lang_code)
    raw_word = strip_wiktextract_markers(entry.word)
    headword, is_starred_or_proto = strip_star(raw_word, lang_code)
    is_reconstructed = is_starred_or_proto or entry.is_reconstruction_page
    if entry.pos == _SOFT_REDIRECT_POS:
        targets = entry.redirects
        return Term(
            lang_code=lang_code,
            headword=headword,
            section=entry.section,
            is_reconstructed=is_reconstructed,
            redirect_headword=targets[0] if len(targets) == 1 else None,
        )
    gloss, tags = entry.first_gloss_and_tags
    return Term(
        lang_code=lang_code,
        headword=headword,
        section=entry.section,
        is_reconstructed=is_reconstructed,
        senses=(Sense(part_of_speech=entry.pos, gloss=gloss, tags=tags),),
        etymology_text=entry.etymology_text or None,
        categories=(
            tuple(dict.fromkeys(entry.categories)) if entry.is_lemma else ()
        ),
    )


def referenced_term(
    raw_lang_code: str, raw_term: str, dash: str | None = None
) -> Term:
    """Build the term an etymology template points at (the ancestor side).

    A reference carries no section (templates don't name one without
    `<id:>`, which isn't resolved yet) and no senses: its inline gloss
    describes this one etymology, not the ancestor's own entry.

    Args:
        raw_lang_code: The ancestor's raw Wiktionary code, Latin-period
            shorthand (e.g. "EL."), or drifted code, resolved here.
        raw_term: The ancestor's term as written in the template, possibly
            starred and/or carrying a trailing "<...>" annotation (e.g.
            "un-<id:reversive>").
        dash: "leading", "trailing", "both", or None: a positionally-
            implied dash to add to the headword if missing (see
            `add_affix_dash`).

    Returns:
        The referenced term, filed under its full language with any
        etymology-only variety recorded separately.
    """
    language_code, variety_code = split_variety(raw_lang_code)
    term = strip_wiktextract_markers(strip_inline_annotation(raw_term))
    headword, is_reconstructed = strip_star(term, variety_code or language_code)
    if dash is not None:
        headword = add_affix_dash(headword, dash)
    return Term(
        lang_code=language_code,
        headword=headword,
        is_reconstructed=is_reconstructed,
        variety_code=variety_code,
    )


def referenced_terms(
    raw_lang_code: str, raw_term: str, dash: str | None = None
) -> list[Term]:
    """Build one referenced term per alternant a reference lists.

    Wiktionary separates alternative forms of one reference with "//"
    (e.g. "try//trixhe//triche") and links each of them.

    Args:
        raw_lang_code: The ancestor's raw Wiktionary code (see
            `referenced_term`).
        raw_term: The ancestor's term as written in the template.
        dash: A positionally-implied dash (see `referenced_term`).

    Returns:
        One term per alternant that names a term, in order.
    """
    return [
        referenced_term(raw_lang_code, alternant, dash)
        for alternant in strip_inline_annotation(raw_term).split("//")
        if has_term(alternant)
    ]


def referenced_term_key(raw_lang_code: str, raw_term: str) -> tuple[str, str]:
    """Return the node key a template reference resolves to.

    Args:
        raw_lang_code: The reference's raw Wiktionary language code.
        raw_term: The reference's term as written, possibly starred.

    Returns:
        The (language code, headword) pair that identifies the node.
    """
    return referenced_term(raw_lang_code, raw_term).key


type TermKey = tuple[str, str]

# Macron and breve, the marks the loader's stub alias also strips.
_LENGTH_MARKS = str.maketrans("", "", "\u0304\u0306")


def length_folded(key: TermKey) -> TermKey:
    """Drop vowel-length marks from a key's headword.

    A form_of target often spells its lemma with macrons or breves the
    lemma's page title omits (la "signō" for "signo").

    Args:
        key: A term key.

    Returns:
        The key with its headword decomposed and its length marks gone.
    """
    lang_code, headword = key
    decomposed = unicodedata.normalize("NFD", headword)
    return lang_code, decomposed.translate(_LENGTH_MARKS)
