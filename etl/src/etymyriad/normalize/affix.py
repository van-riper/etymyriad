"""Read the pieces of an affix-family template and the dashes they imply.

{{prefix}}, {{suffix}}, {{infix}}, and {{confix}} glue each piece onto a
fixed side of a base, and {{surf}} can borrow one of their conventions
through a leading "+type" flag. These rules say which language and
positions a call's pieces use, and which side of each piece the
rendered page adds a dash to.
"""

from typing import TYPE_CHECKING

from etymyriad.normalize.terms import has_term

if TYPE_CHECKING:
    from collections.abc import Iterator


def affix_family_pieces(
    args: dict[str, str], offset: int = 0
) -> Iterator[tuple[int, str]]:
    """Yield each present morpheme term of a same-language affix template.

    Positions start at args["2"]; "altN" (1-based per morpheme) overrides
    the Nth positional term when both are given. A missing or empty piece
    (a morpheme Wiktionary could not identify) is skipped, but still
    counts toward the piece number: a template's dash convention (see
    `AFFIX_HYPHEN_SIDE`) is positional on the *slot*, not on the
    surviving pieces' own order.

    Args:
        args: The template's raw argument mapping.
        offset: Extra positions to skip before args["2"]: 1 for a
            {{surf}} call carrying a leading "+type" flag (see
            `edges_from_entry`), 0 otherwise. "altN" is unaffected: it
            is 1-based per morpheme regardless of where the positional
            args start.

    Yields:
        Each non-empty morpheme term with its 1-based piece number.
    """
    piece = 1
    while str(piece + 1 + offset) in args:
        raw = args.get(f"alt{piece}") or args.get(str(piece + 1 + offset), "")
        if has_term(raw):
            yield piece, raw
        piece += 1


def affix_piece_count(args: dict[str, str], offset: int = 0) -> int:
    """Count an affix-family template's total morpheme slots.

    Counts every slot from args["2"] on, including an empty one (a
    morpheme Wiktionary could not identify); {{prefix}}'s dash
    convention exempts the *last* slot regardless of emptiness elsewhere.

    Args:
        args: The template's raw argument mapping.
        offset: Extra positions to skip before args["2"] (see
            `affix_family_pieces`).

    Returns:
        The total number of morpheme slots.
    """
    count = 0
    while str(count + 2 + offset) in args:
        count += 1
    return count


def _surf_type_flag_lang(flag: str, entry_lang: str) -> str | None:
    """Resolve the language a {{surf}} "+type" flag implies, if any.

    {{surf}}'s optional leading "+type" flag (e.g. "+suf", "+deverbal")
    shifts the language from args["1"] to args["2"], but a minority of
    "+type" flags are themselves language-specific formation labels
    written "+<lang>-<description>" (e.g. "+it-deverbal" for an Italian
    deverbal noun), which carry no separate language argument at all: the
    pieces that follow are already in the entry's own language.
    Wiktextract's own "expansion" field never names a different language
    for these, confirming the label doesn't shift anything: args["2"]
    onward are the same positions an unflagged {{surf}} call would use.

    Args:
        flag: The "+"-prefixed args["1"] value.
        entry_lang: The entry's own Wiktionary language code.

    Returns:
        `entry_lang` if `flag` names it as a formation label, else None
        (a generic flag, whose language comes from args["2"] instead).
    """
    prefix, _, rest = flag[1:].partition("-")
    return entry_lang if rest and prefix == entry_lang else None


def affix_family_lang_and_offset(
    name: str, args: dict[str, str], entry_lang: str
) -> tuple[str, int]:
    """Resolve an affix-family template's language and its piece offset.

    Every affix-family template but {{surf}} always carries the
    language bare in args["1"], with pieces from args["2"] on (offset
    0). {{surf}} adds its optional leading "+type" flag (see
    `_surf_type_flag_lang`): a generic flag shifts the language to
    args["2"] and pieces to args["3"] on (offset 1); a language-specific
    flag names no separate language argument, so it resolves like the
    no-flag case (offset 0) with the entry's own language substituted
    for args["1"].

    Args:
        name: The template's name.
        args: The template's raw argument mapping.
        entry_lang: The entry's own Wiktionary language code.

    Returns:
        The ancestor pieces' language code (possibly empty) and the
        offset `affix_piece_count`/`affix_family_pieces` need.
    """
    raw_arg1 = args.get("1", "")
    if name == "surf" and raw_arg1.startswith("+"):
        lang_code = _surf_type_flag_lang(raw_arg1, entry_lang)
        if lang_code is not None:
            return lang_code, 0
        return args.get("2", ""), 1
    return raw_arg1, 0


# Which side of an affix-family piece carries a positionally-implied dash
# (see `add_affix_dash`). {{affix}}/{{af}}/{{com}}/{{compound}} carry no
# such convention: a piece may be a prefix, root, or suffix in any
# position, so editors must and do write the dash themselves. They are
# absent from this table on purpose.
AFFIX_HYPHEN_SIDE: dict[str, str] = {
    "prefix": "trailing",
    "suffix": "leading",
    "suf": "leading",
    "infix": "both",
}

# The affix template whose dash convention a {{surf}} "+type" flag
# borrows. Wiktextract's "expansion" field confirms each: "+suf" renders
# {{surf|+suf|en|inherit|or}} as "inherit + -or".
_SURF_FLAG_CONVENTIONS: dict[str, str] = {
    "+suf": "suffix",
    "+suffix": "suffix",
    "+pre": "prefix",
    "+prefix": "prefix",
    "+con": "confix",
}


def affix_dash_convention(name: str, args: dict[str, str]) -> str:
    """Return the template name whose dash convention a call follows.

    Every affix-family template follows its own convention, except a
    {{surf}} call whose "+type" flag names one it borrows (see
    `_SURF_FLAG_CONVENTIONS`).

    Args:
        name: The template's name.
        args: The template's raw argument mapping.

    Returns:
        A key for `AFFIX_HYPHEN_SIDE`, `affix_base_piece`, or "confix".
    """
    if name != "surf":
        return name
    return _SURF_FLAG_CONVENTIONS.get(args.get("1", ""), name)


def confix_dash(piece: int, piece_count: int) -> str | None:
    """Return the dash a {{confix}} piece implies by its position.

    A confix's first piece is a prefix and its last a suffix; a middle
    piece, when there are three, is the base.

    Args:
        piece: The 1-based piece number.
        piece_count: The template's total morpheme slot count.

    Returns:
        "trailing", "leading", or None for the base.
    """
    if piece == 1:
        return "trailing"
    if piece == piece_count:
        return "leading"
    return None


def affix_base_piece(name: str, piece_count: int) -> int:
    """Return the 1-based piece number exempt from the dash convention.

    {{prefix}}'s base (the word the prefix chain attaches to) is its
    *last* piece; {{suffix}}/{{suf}}/{{infix}}'s base is always their
    first.

    Args:
        name: The template's name.
        piece_count: The template's total morpheme slot count.

    Returns:
        The exempt piece number.
    """
    return piece_count if name == "prefix" else 1
