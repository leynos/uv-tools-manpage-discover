# Discovery design

## Scope

The command links manual pages installed by uv tools into a user manpath. It
does not install or modify uv tools, and it does not write into their
installation directories. The CLI is the supported public interface.

## Discovery and conflict policy

The configured tool directory contains one direct child directory per installed
tool. Discovery reads regular files directly under each tool's `share/man/man1`
through `share/man/man9` directories. Source symlinks and nested directories
are ignored. Recognized compressed suffixes are `.gz`, `.bz2`, `.xz`, and
`.zst`.

The logical identity of a page is its manual-page filename and section. A
compressed and uncompressed file with the same identity are competing
providers. Multiple tools providing the same identity are also conflicts.
Ambiguous identities are reported and skipped so directory enumeration order
cannot select a provider. The installer does not overwrite destination paths.

## Components

- `policy.py` groups discovered paths by logical page and identifies unique
  providers and conflicts without changing the filesystem.
- `installer.py` reads and writes destination links and the ownership
  manifest. It removes stale links only when the exact link still matches the
  manifest entry.
- `cli.py` resolves command options, obtains the default tool directory by
  invoking `uv tool dir` through Cuprum, and presents the planned or completed
  operation to the user.

The default destination is `$XDG_DATA_HOME/man`, or `~/.local/share/man` when
the variable is unset. `--tool-dir` and `--man-dir` allow explicit paths.

## Filesystem assumptions

The destination and manifest are expected to be in a user-owned directory. The
manifest records only paths created by this command, so cleanup does not claim
unrelated links. Concurrent external changes during a run are outside the
supported operating model. Filesystem errors are surfaced to the caller and
result in a non-zero command status.

## Distribution

The development dependency `build` supplies the frontend for
`make build-release`. Hatchling includes the command's own section one manual
as wheel data under `share/man/man1`. Installation through uv therefore allows
the command to discover its own manual by the same rules as other tools.
