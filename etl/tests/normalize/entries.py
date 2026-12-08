"""Builders for the Wiktextract entries the normalize tests decode."""

import msgspec

from etymyriad.normalize import WiktextractEntry


def template(name: str, *positional: str, **named: str) -> dict[str, object]:
    """Build an etymology template the way Wiktextract records one.

    Args:
        name: The template name.
        *positional: The numbered args, from args["1"] on.
        **named: The named args, such as alt1 or id.

    Returns:
        The raw template.
    """
    numbered = {str(index): value for index, value in enumerate(positional, 1)}
    return {"name": name, "args": numbered | named}


def entry(
    word: str = "x",
    lang_code: str = "en",
    *templates: dict[str, object],
    **fields: object,
) -> WiktextractEntry:
    """Decode a dump entry from its headword, templates, and other fields.

    Args:
        word: The entry's headword.
        lang_code: The entry's language code.
        *templates: Its etymology templates, in page order.
        **fields: Any other entry field, such as senses or categories.

    Returns:
        The decoded entry.
    """
    raw = {
        "word": word,
        "lang_code": lang_code,
        "etymology_templates": list(templates),
        **fields,
    }
    return msgspec.convert(raw, WiktextractEntry)


def form_sense(target: str, *tags: str) -> dict[str, object]:
    """Build a sense that is a form of `target`.

    Returns:
        The raw sense, tagged form-of plus any extra tags.
    """
    return {"tags": ["form-of", *tags], "form_of": [{"word": target}]}


def alt_sense(target: str, *tags: str) -> dict[str, object]:
    """Build a sense naming `target` as its alt_of record.

    Returns:
        The raw sense, carrying only the given tags.
    """
    return {"tags": list(tags), "alt_of": [{"word": target}]}
