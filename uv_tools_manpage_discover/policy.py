"""Decide how manual pages map to links independently of disk state."""

import collections.abc as cabc
import dataclasses as dc
import re
from pathlib import Path, PurePath

_PAGE = re.compile(
    r"(?P<key>[^./\s][^/\s]*\.(?P<section>[1-9])(?:[A-Za-z][0-9A-Za-z]*)?)"
    r"(?:\.(?:gz|xz|bz2|zst))?"
)


@dc.dataclass(frozen=True, slots=True)
class Install:
    """Create a link for a page with a single provider."""

    link: Path
    source: Path


@dc.dataclass(frozen=True, slots=True)
class Remove:
    """Retire an owned link whose source has gone."""

    link: Path
    source: Path


@dc.dataclass(frozen=True, slots=True)
class Conflict:
    """Leave a page alone because its provider or destination is ambiguous."""

    key: str
    sources: tuple[Path, ...]


type Action = Install | Remove | Conflict

type Entries = cabc.Mapping[str, cabc.Mapping[str, Path | None]]


@dc.dataclass(frozen=True, slots=True)
class Snapshot:
    """Describe the providers and the destination at one moment.

    Attributes
    ----------
    root
        Manual directory that holds the sections.
    pages
        Provider sources by logical page name.
    occupied
        Destination filenames and link targets by logical page name.
    stale
        Owned sources that no longer exist.
    """

    root: Path
    pages: cabc.Mapping[str, cabc.Sequence[Path]]
    occupied: Entries
    stale: frozenset[Path]


def page_key(directory: str, name: str) -> str | None:
    """Return the uncompressed page name only for its matching section.

    A subsection such as `3ssl` belongs to the directory of its parent section
    and stays part of the page name.

    Parameters
    ----------
    directory
        Name of the section directory, such as `man3`.
    name
        Filename, with or without a compression suffix.

    Returns
    -------
    str | None
        Logical page name or None for unsupported files.

    Examples
    --------
    >>> page_key("man3", "sample.3.gz")
    'sample.3'
    >>> page_key("man3", "sample.3ssl")
    'sample.3ssl'
    """
    match = _PAGE.fullmatch(name)
    if match and directory == "man" + match["section"]:
        return match["key"]
    return None


def decision(
    sources: cabc.Sequence[PurePath], existing: cabc.Mapping[str, PurePath | None]
) -> str:
    """Classify a logical page given its providers and occupied filenames.

    Parameters
    ----------
    sources
        Every provider of the page.
    existing
        Destination filenames for the page, with the target of each link and
        None for other entries.

    Returns
    -------
    str
        One of install, keep or conflict.

    Examples
    --------
    >>> decision([PurePath("/demo.1")], {})
    'install'
    """
    if len(sources) != 1:
        return "conflict"
    source = sources[0]
    if not existing:
        return "install"
    if existing == {source.name: source}:
        return "keep"
    return "conflict"


def linked_sources(recorded: cabc.Iterable[Path], occupied: Entries) -> frozenset[Path]:
    """Keep recorded sources whose exact links are still in place.

    A link that the user replaced no longer belongs to the command.

    Parameters
    ----------
    recorded
        Sources that earlier runs linked.
    occupied
        Destination filenames and link targets by logical page name.

    Returns
    -------
    frozenset[Path]
        Sources that the command still owns.

    Examples
    --------
    >>> page = Path("/demo/man1/demo.1")
    >>> linked_sources([page], {"demo.1": {"demo.1": None}})
    frozenset()
    """
    return frozenset(
        source
        for source in recorded
        if occupied.get(_key(source), {}).get(source.name) == source
    )


def reconcile(snapshot: Snapshot) -> tuple[Action, ...]:
    """Decide how to bring the destination into line with the providers.

    Parameters
    ----------
    snapshot
        Providers, destination entries and stale sources to compare.

    Returns
    -------
    tuple[Action, ...]
        Removals followed by installations and conflicts.

    Examples
    --------
    >>> page = Path("/demo/man1/demo.1")
    >>> reconcile(Snapshot(Path("/man"), {}, {}, frozenset([page])))[0].link.name
    'demo.1'
    """
    removals = [
        Remove(_link(snapshot.root, source), source)
        for source in sorted(snapshot.stale)
    ]
    return (*removals, *_place(snapshot))


def _key(source: Path) -> str:
    """Name the page that a source provides.

    Returns
    -------
    str
        Logical page name, or an empty string for unsupported files.
    """
    return page_key(source.parent.name, source.name) or ""


def _link(root: Path, source: Path) -> Path:
    """Place a page under the section directory it came from.

    Returns
    -------
    Path
        Destination path.
    """
    return root / source.parent.name / source.name


def _place(snapshot: Snapshot) -> cabc.Iterator[Action]:
    """Propose links for unambiguous pages and report the others.

    Names held by stale links count as free, because removals apply first.

    Yields
    ------
    Action
        An installation or a conflict.
    """
    retired = {source.name for source in snapshot.stale}
    for key, sources in sorted(snapshot.pages.items()):
        existing = {
            name: target
            for name, target in snapshot.occupied.get(key, {}).items()
            if name not in retired
        }
        match decision(sources, existing):
            case "conflict":
                yield Conflict(key, tuple(sources))
            case "install":
                yield Install(_link(snapshot.root, sources[0]), sources[0])
