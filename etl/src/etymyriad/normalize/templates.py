"""Name every etymology template the normalizer reads or skips.

Each generic template is one row: the argument shape its builder reads
and the relation it asserts. A template with a builder of its own is
listed in `edges.py`'s dispatch table instead.
"""

import re
from dataclasses import dataclass
from enum import StrEnum, auto
from typing import TYPE_CHECKING, NamedTuple

from etymyriad.model import RelType, Term
from etymyriad.normalize.terms import has_term, strip_inline_annotation

if TYPE_CHECKING:
    from collections.abc import Mapping


@dataclass(frozen=True, slots=True)
class TemplateContext:
    """What every edge one template call produces shares.

    Attributes:
        dst: The entry's own term.
        anchor: Where on the entry the template sits.
        name: The template's name, with aliases resolved.
    """

    dst: Term
    anchor: str
    name: str


class TemplateShape(StrEnum):
    """Where a generic template keeps its source language and terms."""

    # args["1"] is the entry's own language, args["2"] the ancestor's.
    # args["3"] is the page Wiktionary links to, and args["4"] only the
    # text it shows (e.g. "mare, maris" for "mare"), so it names the
    # ancestor only when args["3"] is empty.
    DIRECTIONAL = auto()
    # Same-language, multi-morpheme templates: args["1"] is shared by
    # every morpheme, and each morpheme sits at a consecutive position
    # from args["2"]. "altN" (1-based per morpheme) overrides the Nth
    # positional term, the way the directional args["4"] overrides
    # args["3"].
    AFFIX_FAMILY = auto()
    # A same-page mention rather than a derivation: args["1"] is the
    # mentioned term's own language, args["2"] its term, and args["3"]
    # overrides it the way "altN" overrides a base term elsewhere.
    MENTION = auto()
    # One source word: args["1"] is its language, args["2"] its term,
    # e.g. {{clipping|en|ponder}} on "pond".
    SINGLE_SOURCE = auto()


class TemplateRule(NamedTuple):
    """How to read one generic template.

    Attributes:
        shape: Where the template keeps its source language and terms.
        rel_type: The relation the template asserts.
    """

    shape: TemplateShape
    rel_type: RelType


_DIRECTIONAL = TemplateShape.DIRECTIONAL
_AFFIX_FAMILY = TemplateShape.AFFIX_FAMILY
_MENTION = TemplateShape.MENTION
_SINGLE_SOURCE = TemplateShape.SINGLE_SOURCE

TEMPLATE_RULES: dict[str, TemplateRule] = {
    "inh": TemplateRule(_DIRECTIONAL, RelType.INHERITED),
    "inherited": TemplateRule(_DIRECTIONAL, RelType.INHERITED),
    "inh+": TemplateRule(_DIRECTIONAL, RelType.INHERITED),
    "bor": TemplateRule(_DIRECTIONAL, RelType.BORROWED),
    "borrowed": TemplateRule(_DIRECTIONAL, RelType.BORROWED),
    "bor+": TemplateRule(_DIRECTIONAL, RelType.BORROWED),
    "lbor": TemplateRule(_DIRECTIONAL, RelType.LEARNED_BORROWING),
    "slbor": TemplateRule(_DIRECTIONAL, RelType.SEMI_LEARNED_BORROWING),
    "der": TemplateRule(_DIRECTIONAL, RelType.DERIVED),
    "derived": TemplateRule(_DIRECTIONAL, RelType.DERIVED),
    "cal": TemplateRule(_DIRECTIONAL, RelType.CALQUE),
    "calque": TemplateRule(_DIRECTIONAL, RelType.CALQUE),
    "uder": TemplateRule(_DIRECTIONAL, RelType.DERIVED),
    "der+": TemplateRule(_DIRECTIONAL, RelType.DERIVED),
    "der-lite": TemplateRule(_DIRECTIONAL, RelType.DERIVED),
    "inh-lite": TemplateRule(_DIRECTIONAL, RelType.INHERITED),
    "ubor": TemplateRule(_DIRECTIONAL, RelType.BORROWED),
    "obor": TemplateRule(_DIRECTIONAL, RelType.BORROWED),
    "learned borrowing": TemplateRule(_DIRECTIONAL, RelType.LEARNED_BORROWING),
    "clq": TemplateRule(_DIRECTIONAL, RelType.CALQUE),
    "pcal": TemplateRule(_DIRECTIONAL, RelType.CALQUE),
    "partial calque": TemplateRule(_DIRECTIONAL, RelType.CALQUE),
    "sl": TemplateRule(_DIRECTIONAL, RelType.SEMANTIC_LOAN),
    "semantic loan": TemplateRule(_DIRECTIONAL, RelType.SEMANTIC_LOAN),
    "translit": TemplateRule(_DIRECTIONAL, RelType.TRANSLITERATION),
    "transliteration": TemplateRule(_DIRECTIONAL, RelType.TRANSLITERATION),
    "abor": TemplateRule(_DIRECTIONAL, RelType.BORROWED),
    "unadapted borrowing": TemplateRule(_DIRECTIONAL, RelType.BORROWED),
    "psm": TemplateRule(_DIRECTIONAL, RelType.BORROWED),
    "pclq": TemplateRule(_DIRECTIONAL, RelType.CALQUE),
    "pseudo-loan": TemplateRule(_DIRECTIONAL, RelType.DERIVED),
    "af": TemplateRule(_AFFIX_FAMILY, RelType.AFFIX),
    "affix": TemplateRule(_AFFIX_FAMILY, RelType.AFFIX),
    "prefix": TemplateRule(_AFFIX_FAMILY, RelType.AFFIX),
    "suffix": TemplateRule(_AFFIX_FAMILY, RelType.AFFIX),
    "suf": TemplateRule(_AFFIX_FAMILY, RelType.AFFIX),
    "infix": TemplateRule(_AFFIX_FAMILY, RelType.AFFIX),
    "com": TemplateRule(_AFFIX_FAMILY, RelType.COMPOUND),
    "compound": TemplateRule(_AFFIX_FAMILY, RelType.COMPOUND),
    "surf": TemplateRule(_AFFIX_FAMILY, RelType.SURFACE_ANALYSIS),
    "blend": TemplateRule(_AFFIX_FAMILY, RelType.BLEND),
    "univerbation": TemplateRule(_AFFIX_FAMILY, RelType.UNIVERBATION),
    "confix": TemplateRule(_AFFIX_FAMILY, RelType.AFFIX),
    "sa-com": TemplateRule(_AFFIX_FAMILY, RelType.COMPOUND),
    "sa-af": TemplateRule(_AFFIX_FAMILY, RelType.AFFIX),
    "contraction": TemplateRule(_AFFIX_FAMILY, RelType.SHORTENING),
    "m": TemplateRule(_MENTION, RelType.MENTION),
    "mention": TemplateRule(_MENTION, RelType.MENTION),
    "m+": TemplateRule(_MENTION, RelType.MENTION),
    "clipping": TemplateRule(_SINGLE_SOURCE, RelType.SHORTENING),
    "back-formation": TemplateRule(_SINGLE_SOURCE, RelType.SHORTENING),
    "bf": TemplateRule(_SINGLE_SOURCE, RelType.SHORTENING),
    "ellipsis": TemplateRule(_SINGLE_SOURCE, RelType.SHORTENING),
    "abbrev": TemplateRule(_SINGLE_SOURCE, RelType.SHORTENING),
    "initialism": TemplateRule(_SINGLE_SOURCE, RelType.SHORTENING),
    "acronym": TemplateRule(_SINGLE_SOURCE, RelType.SHORTENING),
    "short for": TemplateRule(_SINGLE_SOURCE, RelType.SHORTENING),
    "deverbal": TemplateRule(_SINGLE_SOURCE, RelType.DERIVED),
    "nominalization": TemplateRule(_SINGLE_SOURCE, RelType.DERIVED),
    "denominal verb": TemplateRule(_SINGLE_SOURCE, RelType.DERIVED),
    "vrd": TemplateRule(_SINGLE_SOURCE, RelType.DERIVED),
    "apheretic form": TemplateRule(_SINGLE_SOURCE, RelType.SHORTENING),
    "sylabbr": TemplateRule(_SINGLE_SOURCE, RelType.SHORTENING),
    "clipcomp": TemplateRule(_SINGLE_SOURCE, RelType.SHORTENING),
    "reduplication": TemplateRule(_SINGLE_SOURCE, RelType.REDUPLICATION),
}

# Templates that share another template's argument shape and dash
# convention. The anchor still names the template the page uses.
TEMPLATE_NAME_ALIASES: dict[str, str] = {
    "pre": "prefix",
    "com+": "com",
    "compound+": "compound",
    "surface analysis": "surf",
    "univ": "univerbation",
    "back-form": "back-formation",
    "backform": "back-formation",
    "backformation": "back-formation",
    "clip": "clipping",
    "nom": "nominalization",
    "m-lite": "m",
    "con": "confix",
    "ja-com": "ja-compound",
    "ko-etym-Sino": "ko-etym-sino",
}

# {{etymon}} (and its older alias {{ety}}) encode their relations as a
# sequence of positional args: a ":code" (e.g. ":inh", ":der<unc>") applies
# to every term after it until the next ":code". Terms before any code are
# in the entry's own language and assert only a generic "derived from".
# Several codes are spelled-out forms or aliases of one relation.
ETYMON_SUB_REL_TYPES: dict[str, RelType] = {
    "inh": RelType.INHERITED,
    "bor": RelType.BORROWED,
    "ubor": RelType.BORROWED,
    "obor": RelType.BORROWED,
    "lbor": RelType.LEARNED_BORROWING,
    "slbor": RelType.SEMI_LEARNED_BORROWING,
    "der": RelType.DERIVED,
    "derived": RelType.DERIVED,
    "from": RelType.DERIVED,
    "vrd": RelType.DERIVED,
    "uder": RelType.DERIVED,
    "deverbal": RelType.DERIVED,
    "denominal": RelType.DERIVED,
    "denom": RelType.DERIVED,
    "nom": RelType.DERIVED,
    "nominalization": RelType.DERIVED,
    "root": RelType.ROOT,
    "af": RelType.AFFIX,
    "affix": RelType.AFFIX,
    "sa-af": RelType.AFFIX,
    "vrd-af": RelType.AFFIX,
    "afeq": RelType.SURFACE_ANALYSIS,
    "calque": RelType.CALQUE,
    "cal": RelType.CALQUE,
    "clq": RelType.CALQUE,
    "pcal": RelType.CALQUE,
    "partial calque": RelType.CALQUE,
    "blend": RelType.BLEND,
    "univ": RelType.UNIVERBATION,
    "univerbation": RelType.UNIVERBATION,
    "clip": RelType.SHORTENING,
    "clipping": RelType.SHORTENING,
    "bf": RelType.SHORTENING,
    "back-formation": RelType.SHORTENING,
    "ellipsis": RelType.SHORTENING,
    "ellip": RelType.SHORTENING,
    "abbr": RelType.SHORTENING,
    "abbrev": RelType.SHORTENING,
    "abbreviation": RelType.SHORTENING,
    "acro": RelType.SHORTENING,
    "init": RelType.SHORTENING,
    "sylabbr": RelType.SHORTENING,
    "apheretic": RelType.SHORTENING,
    "redup": RelType.REDUPLICATION,
    "reduplication": RelType.REDUPLICATION,
    "metathesis": RelType.METATHESIS,
    "translit": RelType.TRANSLITERATION,
    "transliteration": RelType.TRANSLITERATION,
    "sl": RelType.SEMANTIC_LOAN,
    "semantic loan": RelType.SEMANTIC_LOAN,
    "influence": RelType.INFLUENCE,
    "psm": RelType.BORROWED,
}

# Relations whose several terms are ordered pieces of one word. Several
# terms under any other relation are alternative or joint sources.
PIECEWISE_REL_TYPES = frozenset({
    RelType.AFFIX,
    RelType.BLEND,
    RelType.UNIVERBATION,
    RelType.SURFACE_ANALYSIS,
})


_PARSE_NODE_REPR = re.compile(r"""^\[(?:['"]|<[A-Z]+\()""")


def is_stringified_copy(args: Mapping[str, str]) -> bool:
    """Tell whether a template's args are Wiktextract's parse-node repr.

    Since the 2026-10-01 dump, a call with a template nested in an
    argument is written twice: once expanded, once with that argument as
    a Python repr of the parse nodes. Only the expanded copy is real.

    Args:
        args: A template's arguments.

    Returns:
        True if any argument is a parse-node repr.
    """
    return any(_PARSE_NODE_REPR.match(value) for value in args.values())


def etymon_groups(args: Mapping[str, str]) -> list[tuple[str, list[str]]]:
    """Split an {{etymon}} call's positional args into relation groups.

    Args:
        args: The template's raw argument mapping.

    Returns:
        Each relation code with the raw terms that follow it, in order.
        Terms before any code fall under "from". A missing or "-" term
        is skipped.
    """
    groups: list[tuple[str, list[str]]] = []
    arg_index = 2
    while str(arg_index) in args:
        value = args[str(arg_index)]
        if value.startswith(":"):
            groups.append((strip_inline_annotation(value[1:]), []))
        elif has_term(value):
            if not groups:
                groups.append(("from", []))
            groups[-1][1].append(value)
        arg_index += 1
    return groups


@dataclass(frozen=True, slots=True)
class ImpliedLanguageTemplate:
    """A language-specific template whose source language is fixed.

    Attributes:
        lang_code: The source's language, implied by the template name.
        term_arg: The positional argument holding the source term.
        rel_type: The relation the template asserts.
    """

    lang_code: str
    term_arg: str
    rel_type: RelType


# e.g. {{sa-root|खन्}} names a Sanskrit root, and {{hi-derform|deverb|खेलना}}
# puts a derivation-type code before the Hindi source.
IMPLIED_LANGUAGE_TEMPLATES: dict[str, ImpliedLanguageTemplate] = {
    "sa-root": ImpliedLanguageTemplate("sa", "1", RelType.ROOT),
    "it-deverbal": ImpliedLanguageTemplate("it", "1", RelType.DERIVED),
    "hi-derform": ImpliedLanguageTemplate("hi", "2", RelType.DERIVED),
}

# Templates that state no ancestor -> descendant relation: cognates and
# doublets (siblings, not ancestors), unknown or imitative origins, the
# people a word is named after, and formatting or reference helpers.
IGNORED_TEMPLATES = frozenset({
    "cog",
    "cognate",
    "ncog",
    "noncog",
    "doublet",
    "dbt",
    "piecewise doublet",
    "internationalism",
    "intnat",
    "unk",
    "unknown",
    "unc",
    "uncertain",
    "onomatopoeic",
    "onomatopoeia",
    "onom",
    "coin",
    "coinage",
    "coined",
    "named-after",
    "named-after/list",
    "yesno",
    "glossary",
    "m-g",
    "lit",
    "nonlemma",
    "non-lemma",
    "dercat",
    "etydate",
    "etymid",
    "lang",
    "lg",
    "langname",
    "ref",
    "R",
    "wp",
    "sup",
    "!",
    ",",
    "senseno",
    "sense",
    "taxfmt",
    "taxlink",
    "word",
    "col-top",
    "zh-l",
    "zh-m",
    "ja-r",
    "str left",
    "str index-lite/logic",
    "str_index-lite",
    "fa-xlit",
    "xlit",
    "inc-ext",
    "q",
    "qualifier",
    "gloss",
    "gl",
    "nb...",
    "interproject-box",
    "participle of",
    "circa2",
    "C.E.",
    "CE",
    "egy-h",
    "ic",
    "or else",
    "as-verb set",
    "as-verb-c",
    "hi-verb set",
    "mr-verb set",
    "ca-verb-obj",
    "es-verb-obj",
    "it-verb-obj",
    "gentrade",
    "lena",
    "vern",
    "pagename",
    "smallcaps",
    "commonscat",
    "angbr",
    "IPAfont",
    "wikidata lexeme",
    "PIE word",
    "displaced",
    "metathesis",
    "rebracketing",
    "from",
    "der-lite/lang",
    "nl",
    "s",
    "n-g",
    "defdate",
    "ltc-l",
    "ar-root",
    "liushu",
    "Han compound",
    "och-l",
    "ja-lg",
})
