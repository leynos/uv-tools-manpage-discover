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
`.zst`. A subsection page such as `foo.3ssl` is accepted in the directory of
its parent section.

A missing tool directory is an empty collection, not an error. It is missing
before uv installs its first tool, and after a user deletes it. Links to its
pages can then be retired. The command names the missing directory on standard
error, because a mistyped `--tool-dir` looks the same. Links to pages that
still exist are kept, so a mistyped directory retires nothing. Any other
failure to read the directory is an error.

The logical identity of a page is its filename without a compression suffix, so
`foo.3` and `foo.3ssl` are separate pages. A compressed and uncompressed file
with the same identity are competing providers. Multiple tools providing the
same identity are also conflicts. Ambiguous identities are reported and skipped
so directory enumeration order cannot select a provider. The installer does not
overwrite destination paths.

## Components

- `policy.py` identifies page names, decides which recorded links are still
  owned, and turns a snapshot of the providers and destination into install,
  remove and conflict actions. It does not access the filesystem.
- `installer.py` adapts those decisions to the filesystem. `plan_links` reads
  the tools, links and manifest, builds the snapshot and returns the actions.
  `apply_and_record` carries them out and saves the manifest. It reads each
  link again before removing it, and keeps an entry that no longer matches the
  plan.
- `locations.py` resolves the default directories. `ask_uv` runs `uv tool dir`
  through Cuprum with a deadline, and `tool_directory` validates its answer.
  The lookup is a parameter, so validation can be tested without uv.
- `cli.py` resolves command options, prints the plan, and applies it unless a
  dry run was requested.

These modules are internal to the command. Other projects should run the
command instead of importing them.

The default destination is `$XDG_DATA_HOME/man`, or `~/.local/share/man` when
the variable is unset. `--tool-dir` and `--man-dir` allow explicit paths.

## Partial failure

`apply_and_record` saves the manifest after a failed action so that completed
links stay owned and an unremoved stale link can be retried. If the manifest
itself cannot be saved, the links created by that run are withdrawn. Without a
record, a later run would treat them as foreign and never retire them. The
command prints its plan before applying it, so an error message means that some
of the printed changes were not made.

## Filesystem assumptions

The destination and manifest are expected to be in a user-owned directory. The
manifest records only paths created by this command, so cleanup does not claim
unrelated links. Concurrent external changes during a run are outside the
supported operating model: checking a link again narrows the time in which a
replacement could be removed, but does not close it. Filesystem errors are
surfaced to the caller and result in a non-zero command status.

## Distribution

The development dependency `build` supplies the frontend for
`make build-release`. Hatchling includes the command's own section one manual
as wheel data under `share/man/man1`. Installation through uv therefore allows
the command to discover its own manual by the same rules as other tools.
