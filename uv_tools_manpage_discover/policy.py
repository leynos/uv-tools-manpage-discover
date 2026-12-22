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


def page_key(directory: str, name: str) -> str | None:
    """Return the uncompressed page name only for its matching section.

    A subsection such as `3ssl` belongs to the directory of its parent section
    and stays part of the page name.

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
