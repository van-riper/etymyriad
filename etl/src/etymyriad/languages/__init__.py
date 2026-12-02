"""Bridge Wiktionary language codes and ISO 639 for the ETL."""

from etymyriad.languages._aliases import SHORTHAND_ALIASES
from etymyriad.languages._membership import is_known_language
from etymyriad.languages._model import Language, LanguageKind, LanguageSet
from etymyriad.languages._registry import (
    SNAPSHOT_PATH,
    default_registry,
    is_reconstructed_code,
    resolve_language,
    split_variety,
)
from etymyriad.languages._sources import sync_snapshot

__all__ = [
    "SHORTHAND_ALIASES",
    "SNAPSHOT_PATH",
    "Language",
    "LanguageKind",
    "LanguageSet",
    "default_registry",
    "is_known_language",
    "is_reconstructed_code",
    "resolve_language",
    "split_variety",
    "sync_snapshot",
]
