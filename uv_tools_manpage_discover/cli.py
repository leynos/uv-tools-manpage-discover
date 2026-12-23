"""Present and apply the links planned for installed uv tools."""

import os
import sys
import typing as typ
from pathlib import Path

from cyclopts import App

from .installer import apply_and_record, plan_links
from .locations import manual_directory, tool_directory
from .policy import Action, Conflict, Install, Remove

app = App(name="uv-tools-manpage-discover", result_action="return_value")


def _describe(action: Action) -> str:
    """Render one planned action for the terminal.

    Returns
    -------
    str
        A single report line.
    """
    match action:
        case Install():
            return f"install {action.link} -> {action.source}"
        case Remove():
            return f"remove {action.link}"
        case Conflict():
            return " ".join(["conflict", action.key, *map(str, action.sources)])
        case _:
            typ.assert_never(action)


def _synchronize(tools: Path, manual: Path, *, dry_run: bool) -> bool:
    """Report the plan before changing anything, then apply it.

    Returns
    -------
    bool
        Whether every page had one compatible provider.
    """
    plan = plan_links(tools, manual)
    if not tools.exists():
        print(f"Tool directory not found: {tools}", file=sys.stderr)
    for action in plan.actions:
        print(_describe(action))
    if not dry_run:
        apply_and_record(plan)
    return not any(isinstance(action, Conflict) for action in plan.actions)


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
        success = _synchronize(
            tool_dir or tool_directory(),
            man_dir or manual_directory(os.environ, Path.home()),
            dry_run=dry_run,
        )
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        success = False
    if not success:
        raise SystemExit(1)
