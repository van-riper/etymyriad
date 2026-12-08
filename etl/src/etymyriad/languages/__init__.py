"""Bridge Wiktionary language codes and ISO 639 for the ETL."""

from etymyriad.languages.aliases import SHORTHAND_ALIASES
from etymyriad.languages.membership import is_known_language
from etymyriad.languages.model import Language, LanguageKind, LanguageSet
from etymyriad.languages.registry import (
    SNAPSHOT_PATH,
    default_registry,
    is_reconstructed_code,
    resolve_language,
    split_variety,
)
from etymyriad.languages.sources import sync_snapshot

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
