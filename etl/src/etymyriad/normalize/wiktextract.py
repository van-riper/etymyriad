"""Typed msgspec Structs for a raw Wiktextract dump entry.

Decoding a dump line straight into `WiktextractEntry` skips every field
the normalizer never reads, and encoding one back out is how `filter`
trims the dump.
"""

from typing import TYPE_CHECKING, Annotated, get_args

import msgspec

from etymyriad.model import MAX_SECTION

if TYPE_CHECKING:
    from collections.abc import Iterator

type _NonEmptyText = Annotated[str, msgspec.Meta(min_length=1)]


def section_of(raw: str | None) -> int:
    """Parse Wiktextract's etymology_number, falling back to 0.

    A value that isn't a plain number Postgres's SMALLINT can hold is
    treated as unnumbered rather than failing the entry.

    Returns:
        The section number, or 0.
    """
    if raw is None or not (raw.isascii() and raw.isdigit()):
        return 0
    if int(raw) > MAX_SECTION:
        return 0
    return int(raw)


class _WiktextractFormOf(msgspec.Struct, omit_defaults=True):
    """One raw sense's form_of or alt_of record, as Wiktextract emits it."""

    word: str = ""


class WiktextractRelatedWord(msgspec.Struct, omit_defaults=True):
    """One item of a semantic relation list."""

    word: str = ""


_TABLE_GLOSS_PREFIX = "More information"


class WiktextractSense(msgspec.Struct, omit_defaults=True):
    """One raw entry's sense, as Wiktextract emits it.

    `senseid` holds the sense's {{senseid}} ids, prefixed
    "<lang_code>:".
    """

    glosses: list[str] | None = None
    tags: list[str] = []
    form_of: list[_WiktextractFormOf] = []
    alt_of: list[_WiktextractFormOf] = []
    senseid: list[str] = []
    categories: list[str] = []
    synonyms: list[WiktextractRelatedWord] = []
    antonyms: list[WiktextractRelatedWord] = []
    hypernyms: list[WiktextractRelatedWord] = []
    hyponyms: list[WiktextractRelatedWord] = []
    meronyms: list[WiktextractRelatedWord] = []
    holonyms: list[WiktextractRelatedWord] = []
    related: list[WiktextractRelatedWord] = []
    coordinate_terms: list[WiktextractRelatedWord] = []

    @property
    def is_form_of(self) -> bool:
        """Whether the sense points at a lemma rather than describing one."""
        return "form-of" in self.tags and bool(self.form_of)


class WiktextractTemplate(msgspec.Struct, omit_defaults=True):
    """One raw etymology_templates record, as Wiktextract emits it."""

    name: str = ""
    args: dict[str, str] = {}


class WiktextractLinkedTerm(msgspec.Struct, omit_defaults=True):
    """One Descendants or Derived terms item, as Wiktextract emits it."""

    word: str = ""
    lang_code: str = ""
    descendants: list[WiktextractLinkedTerm] = []


class WiktextractEntry(msgspec.Struct, omit_defaults=True):
    """A decoded Wiktextract dump entry, the ETL's untyped-JSON boundary.

    `word` and `lang_code` are required and non-empty: a dump entry
    missing either names no real word, and silently defaulting them to
    "" would build a bogus term node instead of failing loudly on
    malformed dump input.

    Attributes:
        word: The entry's headword.
        lang_code: The entry's Wiktionary language code.
        etymology_number: The raw "Etymology N" number, if any.
        original_title: The page title, namespace included.
        pos: The part of speech.
        redirects: The pages a soft-redirect entry sends readers to.
        senses: The entry's senses.
        etymology_text: The etymology section's prose.
        etymology_templates: The templates its etymology section uses.
        descendants: Its Descendants list, nested.
        derived: Its Derived terms list.
        categories: The page categories its non-sense templates add.
        synonyms: Its entry-level Synonyms list.
        antonyms: Its entry-level Antonyms list.
        hypernyms: Its entry-level Hypernyms list.
        hyponyms: Its entry-level Hyponyms list.
        meronyms: Its entry-level Meronyms list.
        holonyms: Its entry-level Holonyms list.
        related: Its entry-level Related terms list.
        coordinate_terms: Its entry-level Coordinate terms list.
    """

    word: _NonEmptyText
    lang_code: _NonEmptyText
    etymology_number: str | None = None
    original_title: str = ""
    pos: str | None = None
    redirects: list[str] = []
    senses: list[WiktextractSense] = []
    etymology_text: str | None = None
    etymology_templates: list[WiktextractTemplate] = []
    descendants: list[WiktextractLinkedTerm] = []
    derived: list[WiktextractLinkedTerm] = []
    categories: list[str] = []
    synonyms: list[WiktextractRelatedWord] = []
    antonyms: list[WiktextractRelatedWord] = []
    hypernyms: list[WiktextractRelatedWord] = []
    hyponyms: list[WiktextractRelatedWord] = []
    meronyms: list[WiktextractRelatedWord] = []
    holonyms: list[WiktextractRelatedWord] = []
    related: list[WiktextractRelatedWord] = []
    coordinate_terms: list[WiktextractRelatedWord] = []

    @property
    def section(self) -> int:
        """The entry's etymology section number, 0 when unnumbered."""
        return section_of(self.etymology_number)

    @property
    def is_reconstruction_page(self) -> bool:
        """Whether the entry lives in Wiktionary's Reconstruction namespace."""
        return self.original_title.startswith("Reconstruction:")

    @property
    def is_lemma(self) -> bool:
        """Whether any sense describes the word rather than a form of one."""
        return any(not sense.is_form_of for sense in self.senses)

    @property
    def first_gloss_and_tags(self) -> tuple[str | None, tuple[str, ...]]:
        """The first gloss that is not a rendered table, with its tags.

        A Korean syllable's sense opens on its Hanja reading table,
        which Wiktextract flattens into a "More information..." gloss.

        Returns:
            The gloss and the tags of the sense holding it, or
            (None, ()) when no sense has one.
        """
        for sense in self.senses:
            for gloss in sense.glosses or ():
                if not gloss.startswith(_TABLE_GLOSS_PREFIX):
                    return gloss, tuple(sense.tags)
        return None, ()


def _struct_in(annotation: object) -> type[msgspec.Struct] | None:
    """Find the Struct an annotation names, at any depth.

    Returns:
        The Struct, or None for an annotation of plain values.
    """
    if isinstance(annotation, type) and issubclass(annotation, msgspec.Struct):
        return annotation
    return next(filter(None, map(_struct_in, get_args(annotation))), None)


def _paths_under(
    struct: type[msgspec.Struct],
    prefix: str,
    ancestors: frozenset[type[msgspec.Struct]],
) -> Iterator[str]:
    """Yield the paths below `struct`, cutting at a repeated Struct."""
    lineage = ancestors | {struct}
    for field in msgspec.structs.fields(struct):
        path = f"{prefix}{field.name}"
        yield path
        child = _struct_in(field.type)
        if child is not None and child not in lineage:
            yield from _paths_under(child, f"{path}.", lineage)


def field_paths() -> frozenset[str]:
    """Every dotted field path `WiktextractEntry` decodes.

    A path stops where a Struct repeats on it, so a recursive
    `descendants` list ends at "descendants.descendants".

    Returns:
        Paths such as "senses.form_of.word".
    """
    return frozenset(_paths_under(WiktextractEntry, "", frozenset()))
