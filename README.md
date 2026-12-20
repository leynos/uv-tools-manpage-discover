# uv-tools-manpage-discover

Install manual pages shipped by tools managed with `uv tool` into a user
manpath. The command discovers pages below each installed tool's
`share/man/man[1-9]` directories and creates links in the destination. It
reports filename conflicts and leaves the conflicting pages untouched.

## Install

```sh
uv tool install git+https://github.com/leynos/uv-tools-manpage-discover.git
```

## Use

```sh
uv-tools-manpage-discover
uv-tools-manpage-discover --dry-run
uv-tools-manpage-discover --tool-dir /path/to/uv/tools --man-dir /path/to/man
```

By default, the tool directory comes from `uv tool dir`. The destination is
`$XDG_DATA_HOME/man`, or `~/.local/share/man` when `XDG_DATA_HOME` is unset.
See the [user guide](docs/users-guide.md) for discovery, conflict, and cleanup
behaviour.

## Development

Requires Python 3.13 or newer. From a checkout, run `uv sync --group dev` and
`make all`. The [user guide](docs/users-guide.md) describes the project gates.
