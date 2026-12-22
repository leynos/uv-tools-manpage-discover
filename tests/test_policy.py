"""Check page identity and provider decisions without a filesystem."""

from pathlib import PurePath

import pytest
from hypothesis import given
from hypothesis import strategies as st

from uv_tools_manpage_discover.policy import decision, page_key

_PATHS = st.sampled_from([
    PurePath("/tools", tool, name)
    for tool in ("alpha", "beta")
    for name in ("foo.1", "foo.1.gz")
])


@given(
    st.integers(1, 9),
    st.sampled_from(["", "x", "ssl", "p3", "pm"]),
    st.sampled_from(["", ".gz", ".xz", ".bz2", ".zst"]),
)
def test_compression_preserves_identity(
    section: int, subsection: str, compression: str
) -> None:
    """Compressed pages and subsections keep one name in their section."""
    key = f"example.tool.{section}{subsection}"
    assert page_key(f"man{section}", key + compression) == key, (
        "Compression changed identity"
    )


@pytest.mark.parametrize(
    ("directory", "name"),
    [
        ("man2", "example.tool.1"),
        ("man2", "example.1x.gz"),
        ("man1", "example.3ssl"),
        ("man0", "example.0"),
        ("man1", "example.1.lzma"),
        ("man1", "example.1x-"),
        ("man1", ".1"),
        ("man1", "README"),
    ],
)
def test_unsupported_names(directory: str, name: str) -> None:
    """Pages outside their section and unknown formats are not manuals."""
    assert page_key(directory, name) is None, "Unsupported name accepted"


@given(
    st.lists(_PATHS, max_size=3),
    st.dictionaries(
        st.sampled_from(["foo.1", "foo.1.gz"]), st.none() | _PATHS, max_size=2
    ),
)
def test_decision(
    sources: list[PurePath], existing: dict[str, PurePath | None]
) -> None:
    """Only a sole provider with a free or matching destination is accepted."""
    expected = "conflict"
    if len(sources) == 1 and not existing:
        expected = "install"
    elif len(sources) == 1 and existing == {sources[0].name: sources[0]}:
        expected = "keep"
    assert decision(sources, existing) == expected, "Wrong classification"
