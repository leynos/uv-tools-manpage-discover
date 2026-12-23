# User guide

This guide describes `uv-tools-manpage-discover` 0.1.0. It is for people who
run the command to read the manuals of their uv tools, and for operators who
manage those tools for others. It covers installation, page discovery,
conflicts and cleanup.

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

`man` usually finds `~/.local/share/man` when `~/.local/bin` is on `PATH`. If a
custom `XDG_DATA_HOME` or `--man-dir` selects another directory, add it to
`MANPATH`. The trailing colon keeps the default search path:

```sh
export MANPATH="/path/to/man:"
man -w uv-tools-manpage-discover
```

`man -w` prints the location of the page when `man` can find it.

Discovery checks direct tool directories under the uv tools directory and their
direct `share/man/man1` through `share/man/man9` directories. It accepts
regular manual page files, including `.gz`, `.bz2`, `.xz`, and `.zst` pages. A
subsection page such as `foo.3ssl` belongs in the directory of its parent
section, `man3`, and is separate from `foo.3`. Files with other names are
ignored. Discovery does not follow symlinked source pages or search nested
directories.

If the tools directory does not exist, the command says so on standard error
and treats it as empty. It exits with status 0, removes links that it made to
pages that no longer exist, and keeps the others.

## Conflicts and cleanup

Pages with the same logical name and section conflict, including compressed and
uncompressed forms. Multiple installed tools providing the same page also
conflict. Conflicting pages are reported and skipped. Existing destination
files and links are never overwritten. The command exits with status 1 when it
reports a conflict or an operational error, and status 0 otherwise.

The destination contains `.uv-tools-manpage-discover.json`, which records the
exact links managed by the command. On later runs, links recorded there are
removed when their source page is no longer available. Cleanup only removes a
link when it still matches the recorded source and destination. If the manifest
cannot be saved, the command removes the links it has just created and exits
with status 1, so that a later run can create and own them. The manifest and
links are intended for a user-owned man directory; concurrent external changes
during a run are unsupported.

## Project checks

The project requires Python 3.13 or newer. Run `uv sync --group dev` followed by
`make all` to run formatting checks, lint, type checking, and tests. Run
`make markdownlint` when editing documentation.
