"""Resolve the default tool and manual directories."""

import collections.abc as cabc
from pathlib import Path

from cuprum import Program, ProgramCatalogue, sh

UV_TIMEOUT = 10.0


def ask_uv() -> str:
    """Return what `uv tool dir` prints.

    An unavailable or unresponsive uv raises `OSError`.

    Returns
    -------
    str
        Standard output without its final newline.

    Raises
    ------
    ValueError
        If uv reports a failure.
    """
    program = Program("uv")
    catalogue = ProgramCatalogue.from_programs(program, name="discovery")
    # Forced colour applies to pipes too, and would put escapes in the path.
    command = sh.make(program, catalogue=catalogue)("tool", "dir", "--color", "never")
    result = command.run_sync(timeout=UV_TIMEOUT)
    if result.exit_code:
        message = f"uv tool dir failed: {(result.stderr or '').strip()}"
        raise ValueError(message)
    return (result.stdout or "").removesuffix("\n")


def tool_directory(lookup: cabc.Callable[[], str] = ask_uv) -> Path:
    """Accept only one absolute path from the lookup.

    Errors from the lookup propagate unchanged.

    Parameters
    ----------
    lookup
        Source of the answer (defaults to asking uv).

    Returns
    -------
    Path
        Directory containing the installed tools.

    Raises
    ------
    ValueError
        If the answer is not a single absolute path.

    Examples
    --------
    >>> tool_directory(lambda: "/opt/tools").as_posix()
    '/opt/tools'
    """
    answer = lookup()
    path = Path(answer)
    if "\n" in answer or not path.is_absolute():
        message = f"uv tool dir returned an invalid path: {answer!r}"
        raise ValueError(message)
    return path


def manual_directory(environ: cabc.Mapping[str, str], home: Path) -> Path:
    """Ignore relative XDG paths as required by the base directory convention.

    Parameters
    ----------
    environ
        Environment variables of the caller.
    home
        Home directory of the caller.

    Returns
    -------
    Path
        User manual root.

    Examples
    --------
    >>> manual_directory({"XDG_DATA_HOME": "/data"}, Path("/home/me")).as_posix()
    '/data/man'
    """
    data = Path(environ.get("XDG_DATA_HOME", ""))
    return (data if data.is_absolute() else home / ".local/share") / "man"
