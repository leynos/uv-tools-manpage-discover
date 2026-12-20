# User guide

## Install

Install the command with uv:

```sh
uv tool install git+https://github.com/leynos/uv-tools-manpage-discover.git
```

The command is `uv-tools-manpage-discover`. A local checkout can be installed
with `uv tool install .` from the repository root.

## Discover and install pages

Run the command to discover manual pages exposed by installed uv tools and link
them into the user manpath:

```sh
uv-tools-manpage-discover
```

Use `--dry-run` to list planned links without changing the filesystem. Use
`--tool-dir PATH` to select the uv tools directory and `--man-dir PATH` to
select the destination man directory. By default, the tool directory is queried
from `uv tool dir` through Cuprum. The default destination is
`$XDG_DATA_HOME/man`, falling back to `~/.local/share/man`.

Discovery checks direct tool directories under the uv tools directory and their
direct `share/man/man1` through `share/man/man9` directories. It accepts
regular manual page files, including `.gz`, `.bz2`, `.xz`, and `.zst` pages. It
does not follow symlinked source pages or search nested directories.

## Conflicts and cleanup

Pages with the same logical name and section conflict, including compressed and
uncompressed forms. Multiple installed tools providing the same page also
conflict. Conflicting pages are reported and skipped. Existing destination
files and links are never overwritten. The command exits with status 1 when it
reports a conflict or an operational error, and status 0 otherwise.

The destination contains `.uv-tools-manpage-discover.json`, which records the
exact links managed by the command. On later runs, links recorded there are
removed when their source page is no longer available. Cleanup only removes a
link when it still matches the recorded source and destination. The manifest
and links are intended for a user-owned man directory; concurrent external
changes during a run are unsupported.

## Project checks

The project requires Python 3.13 or newer. Run `uv sync --group dev` followed by
`make all` to run formatting checks, lint, type checking, and tests. Run
`make markdownlint` when editing documentation.
