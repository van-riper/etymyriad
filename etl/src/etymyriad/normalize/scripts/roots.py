"""Rules for the root boxes and root categories of a few languages.

Semitic languages, Sanskrit, and Navajo file a word under the root it is
built on, in a root box template or a category the box leaves behind.
"""

import re
from typing import TYPE_CHECKING

from etymyriad.model import EtymEdge, RelType
from etymyriad.normalize.terms import referenced_terms

if TYPE_CHECKING:
    from collections.abc import Iterator

    from etymyriad.model import Term
    from etymyriad.normalize.templates import TemplateContext
    from etymyriad.normalize.wiktextract import WiktextractEntry

# A root with an id names it in parentheses, e.g. "वृ (cover)".
PARENTHESIZED_ROOT_ID = re.compile(r"(?P<root>.+) \((?P<id>[^()]+)\)")

# Semitic root boxes fix the roots' language, e.g. {{ar-rootbox|ش غ ل}}.
ROOT_BOX_LANGUAGES: dict[str, str] = {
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


def edges_from_root_box(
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


def edges_from_root_categories(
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
        if match := PARENTHESIZED_ROOT_ID.fullmatch(root):
            root, wiktionary_id = match["root"], match["id"]
        for src in referenced_terms(entry.lang_code, root):
            yield EtymEdge(
                src=src,
                dst=dst,
                rel_type=RelType.ROOT,
                anchor=anchor,
                src_wiktionary_id=wiktionary_id,
            )
