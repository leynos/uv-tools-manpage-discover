"""Resolve user defaults and expose the manual installer."""

import os
import sys
from pathlib import Path

from cuprum import Program, ProgramCatalogue, sh
from cyclopts import App

from .installer import synchronize

app = App(name="uv-tools-manpage-discover", result_action="return_value")


def _tool_dir() -> Path:
    """Let uv resolve its configured tool storage location.

    Returns
    -------
    Path
        Absolute tool directory reported by uv.

    Raises
    ------
    ValueError
        If uv fails or returns an invalid path.
    """
    program = Program("uv")
    catalogue = ProgramCatalogue.from_programs(program, name="discovery")
    result = sh.make(program, catalogue=catalogue)("tool", "dir").run_sync(timeout=10)
    path = (result.stdout or "").removesuffix("\n")
    invalid = not Path(path).is_absolute() or "\n" in path
    if result.exit_code or invalid:
        message = f"uv tool dir failed: {result.stderr or path}"
        raise ValueError(message)
    return Path(path)


def _manual_dir() -> Path:
    """Ignore relative XDG paths as required by the base directory convention.

    Returns
    -------
    Path
        User manual root.
    """
    data = Path(os.environ.get("XDG_DATA_HOME", ""))
    return (data if data.is_absolute() else Path.home() / ".local/share") / "man"


@app.default
def _install(
    *, tool_dir: Path | None = None, man_dir: Path | None = None, dry_run: bool = False
) -> None:
    """Link installed uv tools' manual pages into the user manpath.

    Parameters
    ----------
    tool_dir
        Tool collection (defaults to the output of uv tool dir).
    man_dir
        Destination containing section directories (defaults to XDG data/man).
    dry_run
        Print proposed changes without writing files.

    Raises
    ------
    SystemExit
        On an installation failure or conflict.
    """
    try:
        success = synchronize(
            tool_dir or _tool_dir(), man_dir or _manual_dir(), dry_run=dry_run
        )
    except (OSError, ValueError, TimeoutError) as error:
        print(error, file=sys.stderr)
        success = False
    if not success:
        raise SystemExit(1)
