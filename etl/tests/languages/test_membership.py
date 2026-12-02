"""Tests for the dump filter's language check."""

import pytest

from etymyriad.languages import is_known_language


@pytest.mark.parametrize(
    ("lang_code", "expected"),
    [
        pytest.param("la", True, id="known"),
        pytest.param("ine-grp-pro", True, id="unknown-ie-prefix"),
        pytest.param("sem-xyz", True, id="unknown-family-prefix"),
        pytest.param("xx-nonexistent", False, id="unknown"),
    ],
)
def test_is_known_language(lang_code: str, *, expected: bool) -> None:
    """Any code the registry resolves is kept, whatever its family."""
    assert is_known_language(lang_code) is expected
