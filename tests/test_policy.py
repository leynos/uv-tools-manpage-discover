"""Check page identity and provider decisions without a filesystem."""

import itertools as it
from pathlib import Path, PurePath

import pytest
from hypothesis import given
from hypothesis import strategies as st

from uv_tools_manpage_discover.policy import (
    Action,
    Conflict,
    Install,
    Remove,
    Snapshot,
    decision,
    linked_sources,
    page_key,
    reconcile,
)

_PATHS = st.sampled_from([
    PurePath("/tools", tool, name)
    for tool in ("alpha", "beta")
    for name in ("foo.1", "foo.1.gz")
])
_SOURCES = [
    Path("/tools", tool, "man1", name)
    for tool in ("alpha", "beta")
    for name in ("foo.1", "foo.1.gz", "bar.1")
]
_TARGETS = st.none() | st.sampled_from(_SOURCES)
_OCCUPIED = st.fixed_dictionaries(
    {},
    optional={
        "foo.1": st.dictionaries(st.sampled_from(["foo.1", "foo.1.gz"]), _TARGETS),
        "bar.1": st.dictionaries(st.just("bar.1"), _TARGETS),
    },
)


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


@given(st.sets(st.sampled_from(_SOURCES)), _OCCUPIED)
def test_ownership_needs_the_exact_link(
    recorded: set[Path], occupied: dict[str, dict[str, Path | None]]
) -> None:
    """A recorded source is owned only while its own link remains."""
    links = {target for names in occupied.values() for target in names.values()}
    owned = linked_sources(recorded, occupied)
    assert owned <= recorded & links, "Claimed an unrecorded or replaced link"
    for source in recorded - owned:
        held = [names.get(source.name) for names in occupied.values()]
        assert source not in held, "Lost an intact link"


def _page(source: Path) -> str:
    """Name the page that a sample source provides.

    Returns
    -------
    str
        Filename without its compression suffix.
    """
    return source.name.removesuffix(".gz")


def _placement(
    key: str, group: list[Path], existing: dict[str, Path | None]
) -> list[Action]:
    """Turn the decision for one page into the actions it calls for.

    Returns
    -------
    list[Action]
        At most one installation or conflict.
    """
    match decision(group, existing):
        case "install":
            return [Install(Path("/man/man1", group[0].name), group[0])]
        case "conflict":
            return [Conflict(key, tuple(group))]
        case _:
            return []


@given(
    st.sets(st.sampled_from(_SOURCES)), st.sets(st.sampled_from(_SOURCES)), _OCCUPIED
)
def test_reconciliation(
    present: set[Path], recorded: set[Path], occupied: dict[str, dict[str, Path | None]]
) -> None:
    """Retire stale links first, then decide each page as if they had gone."""
    stale = linked_sources(recorded, occupied) - present
    retired = {source.name for source in stale}
    pages: dict[str, list[Path]] = {}
    expected: list[Action] = [
        Remove(Path("/man/man1", source.name), source) for source in sorted(stale)
    ]
    for key, group in it.groupby(sorted(present, key=_page), _page):
        pages[key] = sorted(group)
        entries = occupied.get(key, {}).items()
        existing = {name: to for name, to in entries if name not in retired}
        expected += _placement(key, pages[key], existing)
    actions = reconcile(Snapshot(Path("/man"), pages, occupied, stale))
    assert list(actions) == expected, "Wrong actions"


def test_replaced_page_is_not_a_conflict() -> None:
    """A new form of a page takes over from the stale link to the old one."""
    old, new = Path("/tools/a/man1/foo.1"), Path("/tools/a/man1/foo.1.gz")
    occupied = {"foo.1": {old.name: old}}
    snapshot = Snapshot(Path("/man"), {"foo.1": [new]}, occupied, frozenset([old]))
    removal, installation = reconcile(snapshot)
    assert removal == Remove(Path("/man/man1/foo.1"), old), "Stale link not retired"
    assert installation == Install(Path("/man/man1/foo.1.gz"), new), (
        "Stale link blocked its replacement"
    )
