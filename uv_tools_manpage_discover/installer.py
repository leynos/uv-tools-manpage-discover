"""Plan links for direct package data, then apply and record them."""

import collections as co
import collections.abc as cabc
import dataclasses as dc
import json
import stat
import tempfile
import typing as typ
from pathlib import Path

from .policy import (
    Action,
    Entries,
    Install,
    Remove,
    Snapshot,
    linked_sources,
    page_key,
    reconcile,
)

_RECORD = ".uv-tools-manpage-discover.json"


@dc.dataclass(frozen=True, slots=True)
class Plan:
    """Describe the changes that reconcile one manual directory.

    Attributes
    ----------
    record
        Ownership manifest to update.
    recorded
        Sources listed in the manifest when the plan was made.
    owned
        Recorded sources whose links are still in place.
    actions
        Changes and conflicts in the order they apply.
    """

    record: Path
    recorded: frozenset[Path]
    owned: frozenset[Path]
    actions: tuple[Action, ...]


def _directory(path: Path) -> bool:
    """Distinguish missing directories from denied reads, ignoring symlinks.

    Returns
    -------
    bool
        Whether the entry is a real directory.
    """
    try:
        return stat.S_ISDIR(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def _discover(root: Path) -> dict[str, list[Path]]:
    """Read only real directories beneath the configured tool root.

    A missing root holds no tools. An unreadable entry raises `OSError`.

    Returns
    -------
    dict[str, list[Path]]
        Sources indexed by logical page name.
    """
    pages: dict[str, list[Path]] = co.defaultdict(list)
    try:
        tools = sorted(root.resolve(strict=True).iterdir())
    except FileNotFoundError:
        return pages
    for tool in tools:
        share = tool / "share"
        manual = share / "man"
        if all(map(_directory, (tool, share, manual))):
            _collect(manual, pages)
    return pages


def _collect(manual: Path, pages: dict[str, list[Path]]) -> None:
    """Group regular files by section and uncompressed name."""
    for key, path in _pages(manual, destination=False):
        if stat.S_ISREG(path.lstat().st_mode):
            pages[key].append(path)


def _pages(root: Path, *, destination: bool) -> cabc.Iterator[tuple[str, Path]]:
    """Enumerate recognized manual names without following section symlinks.

    Yields
    ------
    tuple[str, Path]
        Logical page identity and physical path.

    Raises
    ------
    ValueError
        If the destination section redirects writes.
    """
    for name in _SECTIONS:
        section = root / name
        if destination and section.is_symlink():
            message = f"Unsafe manual section: {section}"
            raise ValueError(message)
        if _directory(section):
            yield from _section_pages(section)


def _section_pages(section: Path) -> cabc.Iterator[tuple[str, Path]]:
    """Filter entries by section and compression format.

    Yields
    ------
    tuple[str, Path]
        Supported pages in the supplied section.
    """
    for path in section.iterdir():
        if key := page_key(section.name, path.name):
            yield key, path


_SECTIONS = tuple(f"man{i}" for i in range(1, 10))


def _target(link: Path) -> Path | None:
    """Read the actual target without following any dangling links.

    An entry that cannot be inspected or read raises `OSError`.

    Returns
    -------
    Path | None
        Symlink destination or None for other entries.
    """
    return link.readlink() if stat.S_ISLNK(link.lstat().st_mode) else None


def _destinations(root: Path) -> Entries:
    """Index occupied names and refuse redirected section directories.

    An unreadable entry raises `OSError`. A redirected section raises
    `ValueError`.

    Returns
    -------
    Entries
        Occupied filenames and link targets by logical page.
    """
    entries: dict[str, dict[str, Path | None]] = co.defaultdict(dict)
    for key, path in _pages(root, destination=True):
        entries[key][path.name] = _target(path)
    return entries


def _read_manifest(record: Path) -> object:
    """Load a regular manifest or default to an empty list on first use.

    Returns
    -------
    object
        Unvalidated JSON data.

    Raises
    ------
    ValueError
        If the manifest is not a regular file.
    """
    try:
        mode = record.lstat().st_mode
    except FileNotFoundError:
        return []
    if not stat.S_ISREG(mode):
        message = f"Expected a regular ownership file: {record}"
        raise ValueError(message)
    return json.loads(record.read_text(encoding="utf-8"))


def _ownership(record: Path) -> frozenset[Path]:
    """Accept only absolute source paths with validated manual filenames.

    Returns
    -------
    frozenset[Path]
        Sources linked by earlier runs.

    Raises
    ------
    ValueError
        If the manifest contains invalid entries.
    """
    data = _read_manifest(record)
    if not _valid_manifest(data):
        message = f"Invalid ownership file: {record}"
        raise ValueError(message)
    return frozenset(map(Path, data))


def _valid_manifest(data: object) -> typ.TypeGuard[list[str]]:
    """Validate all entries before considering any deletions.

    Returns
    -------
    TypeGuard[list[str]]
        Whether the manifest is a list of supported source paths.
    """
    return isinstance(data, list) and all(map(_valid_source, data))


def _valid_source(value: object) -> bool:
    """Prevent unexpected ledger entries from directing cleanup.

    Returns
    -------
    bool
        Whether the record names a recognized page.
    """
    if not isinstance(value, str):
        return False
    path = Path(value)
    return (
        path.is_absolute()
        and ".." not in path.parts
        and bool(page_key(path.parent.name, path.name))
    )


def _save(record: Path, owned: cabc.Set[Path]) -> None:
    """Publish a complete manifest atomically."""
    with tempfile.NamedTemporaryFile(dir=record.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(json.dumps(sorted(map(str, owned))).encode())
            handle.flush()
            temp.replace(record)
        finally:
            temp.unlink(missing_ok=True)


def _is_missing(source: Path) -> bool:
    """Treat only absence as removal so that denied reads propagate.

    Returns
    -------
    bool
        Whether the source no longer exists.
    """
    try:
        source.stat()
    except FileNotFoundError:
        return True
    return False


def plan_links(tools: Path, manual: Path) -> Plan:
    """Compare the tools, links and manifest without changing any of them.

    An unreadable directory raises `OSError`. A redirected section directory or
    an invalid manifest raises `ValueError`.

    Parameters
    ----------
    tools
        Tool directory, with one child directory for each tool.
    manual
        Destination that holds the section directories and ownership manifest.

    Returns
    -------
    Plan
        Removals followed by installations and conflicts.

    Examples
    --------
    Inspect an isolated collection with
    `plan_links(Path("tools"), Path("man")).actions`.
    """
    pages = _discover(tools)
    occupied = _destinations(manual)
    record = manual / _RECORD
    recorded = _ownership(record)
    owned = linked_sources(recorded, occupied)
    stale = frozenset(filter(_is_missing, owned))
    actions = reconcile(Snapshot(manual, pages, occupied, stale))
    return Plan(record, recorded, owned, actions)


def _unlink(link: Path, source: Path) -> None:
    """Remove a link only while it still leads to its recorded source.

    The entry may have changed since it was planned or created. An entry that
    cannot be inspected or removed raises `OSError`.
    """
    try:
        target = _target(link)
    except FileNotFoundError:
        return
    if target == source:
        link.unlink()


def apply_and_record(plan: Plan) -> None:
    """Apply a plan, then record ownership even if an action failed.

    Completed changes are recorded before an `OSError` from a later action
    propagates. If the manifest cannot be saved, the links created by this call
    are removed, because a later run could not tell them from foreign links.
    An entry that replaced a link after planning is kept and is not owned.

    Parameters
    ----------
    plan
        Changes that `plan_links` returned.

    Examples
    --------
    Apply an isolated collection with
    `apply_and_record(plan_links(Path("tools"), Path("man")))`.
    """
    owned = set(plan.owned)
    created: list[Install] = []
    try:
        for action in plan.actions:
            match action:
                case Remove():
                    _unlink(action.link, action.source)
                    owned.discard(action.source)
                case Install():
                    action.link.parent.mkdir(parents=True, exist_ok=True)
                    action.link.symlink_to(action.source)
                    created.append(action)
                    owned.add(action.source)
    finally:
        if owned != plan.recorded:
            _record(plan.record, owned, created)


def _record(record: Path, owned: cabc.Set[Path], created: list[Install]) -> None:
    """Withdraw new links unless the manifest that owns them is saved."""
    try:
        _save(record, owned)
    except BaseException:
        for action in created:
            _unlink(action.link, action.source)
        raise
