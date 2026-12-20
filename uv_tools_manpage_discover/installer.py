"""Discover direct package data and reconcile links created by this command."""

import collections as co
import collections.abc as cabc
import json
import stat
import tempfile
import typing as typ
from pathlib import Path

from .policy import decision, page_key

_RECORD = ".uv-tools-manpage-discover.json"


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

    Returns
    -------
    dict[str, list[Path]]
        Sources indexed by logical page name.
    """
    pages: dict[str, list[Path]] = co.defaultdict(list)
    for tool in sorted(root.iterdir()):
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

    Returns
    -------
    Path | None
        Symlink destination or None for other entries.
    """
    return link.readlink() if stat.S_ISLNK(link.lstat().st_mode) else None


def _destinations(root: Path) -> dict[str, dict[str, Path | None]]:
    """Index occupied names and refuse redirected section directories.

    Returns
    -------
    dict[str, dict[str, Path | None]]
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


def _ownership(record: Path) -> set[Path]:
    """Accept only absolute source paths with validated manual filenames.

    Returns
    -------
    set[Path]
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
    return {Path(item) for item in data}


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


def _save(record: Path, owned: set[Path]) -> None:
    """Publish a complete manifest atomically."""
    with tempfile.NamedTemporaryFile(dir=record.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(json.dumps(sorted(map(str, owned))).encode())
            handle.flush()
            temp.replace(record)
        finally:
            temp.unlink(missing_ok=True)


def _prune(
    root: Path,
    current: dict[str, dict[str, Path | None]],
    owned: set[Path],
    *,
    dry_run: bool,
) -> set[Path]:
    """Only retire vanished sources whose exact link remains in place.

    Returns
    -------
    set[Path]
        Retained ownership entries.
    """
    retained = set()
    for source in sorted(owned):
        key = page_key(source.parent.name, source.name)
        if not key or current[key].get(source.name) != source:
            continue
        try:
            source.stat()
        except FileNotFoundError:
            link = root / source.parent.name / source.name
            print("remove", link)
            if not dry_run:
                link.unlink()
            del current[key][source.name]
        else:
            retained.add(source)
    return retained


def synchronize(tools: Path, manual: Path, *, dry_run: bool) -> bool:
    """Install unambiguous links and return whether all pages reconciled.

    Returns
    -------
    bool
        True if every logical page had a unique, compatible provider.

    Examples
    --------
    Preview an isolated collection with
    `synchronize(Path("tools"), Path("man"), dry_run=True)`.
    """
    pages = _discover(tools.resolve(strict=True))
    current = _destinations(manual)
    record = manual / _RECORD
    previous = _ownership(record)
    owned = _prune(manual, current, previous, dry_run=dry_run)
    success = True
    try:
        for key, sources in sorted(pages.items()):
            action = decision(sources, current[key])
            match action:
                case "conflict":
                    print("conflict", key, *sources)
                    success = False
                case "install":
                    source = sources[0]
                    _install(manual, source, owned, dry_run=dry_run)
    finally:
        if not dry_run and previous != owned:
            _save(record, owned)
    return success


def _install(manual: Path, source: Path, owned: set[Path], *, dry_run: bool) -> None:
    """Record ownership only after exclusive symlink creation succeeds."""
    link = manual / source.parent.name / source.name
    print("install", link, "->", source)
    if not dry_run:
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(source)
        owned.add(source)
