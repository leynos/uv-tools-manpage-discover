"""Identify alternate encodings of a manual page independently of disk state."""

import collections.abc as cabc
import re
from pathlib import PurePath

_PAGE = re.compile(
    r"(?P<key>[^./\s][^/\s]*\.(?P<section>[1-9]))(?:\.(?:gz|xz|bz2|zst))?"
)


def page_key(directory: str, name: str) -> str | None:
    """Return the uncompressed page name only for its matching section.

    Returns
    -------
    str | None
        Logical page name or None for unsupported files.

    Examples
    --------
    >>> page_key("man3", "sample.3.gz")
    'sample.3'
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
