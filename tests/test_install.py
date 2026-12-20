"""Exercise the CLI against an isolated uv tool collection."""

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pytest_bdd import given as precondition
from pytest_bdd import scenario, then, when

from uv_tools_manpage_discover.cli import app
from uv_tools_manpage_discover.policy import page_key


def _page(root: Path, tool: str = "sample", name: str = "foo.1") -> Path:
    """Supply a package data file.

    Returns
    -------
    Path
        Installed sample source.
    """
    path = root / "tools" / tool / "share/man/man1" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("manual", encoding="utf-8")
    return path


def _run(root: Path, *options: str) -> None:
    """Invoke discovery with isolated roots."""
    app(["--tool-dir", str(root / "tools"), "--man-dir", str(root / "man"), *options])


@scenario("install.feature", "Installation and removal")
def test_lifecycle() -> None:
    """Exercise installation, idempotence and cleanup."""


@precondition("a tool with a section one manual")
def install_tool(tmp_path: Path) -> None:
    """Populate an isolated tool directory."""
    _page(tmp_path)


@when("the installer runs twice")
def sync_twice(tmp_path: Path) -> None:
    """Repeat the same command."""
    _run(tmp_path)
    _run(tmp_path)


@then("the manual is linked once")
def check_link(tmp_path: Path) -> None:
    """Verify the exact source of the installed manual."""
    link = tmp_path / "man/man1/foo.1"
    assert link.readlink() == tmp_path / "tools/sample/share/man/man1/foo.1", (
        "Wrong provider"
    )


@when("the tool is uninstalled and the installer runs")
def uninstall(tmp_path: Path) -> None:
    """Move the tool outside the collection and synchronize."""
    (tmp_path / "tools/sample").rename(tmp_path / "removed")
    _run(tmp_path)


@then("the managed link disappears")
def check_removed(tmp_path: Path) -> None:
    """Reject leftover dangling links."""
    assert not (tmp_path / "man/man1/foo.1").is_symlink(), "Stale link retained"


def test_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Use real uv discovery with a custom XDG directory."""
    page = _page(tmp_path)
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "tools"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    app(["--dry-run"])
    assert not (tmp_path / "man").exists(), "Preview wrote to disk"
    app([])
    assert (tmp_path / "man/man1/foo.1").readlink() == page, "Incorrect default roots"


@pytest.mark.parametrize("kind", ["file", "link", "duplicate", "compressed"])
def test_conflict(tmp_path: Path, kind: str) -> None:
    """Keep unrelated destinations and never pick a provider by scan order."""
    _page(tmp_path)
    other = _page(tmp_path, name="bar.1.gz")
    link = tmp_path / "man/man1/foo.1"
    link.parent.mkdir(parents=True)
    match kind:
        case "file":
            link.write_text("keep", encoding="utf-8")
        case "link":
            link.symlink_to("missing")
        case _:
            _page(tmp_path, "second", "foo.1.gz" if kind == "compressed" else "foo.1")
    with pytest.raises(SystemExit) as error:
        _run(tmp_path)
    assert error.value.code == 1, "Conflict went unreported"
    assert (link.parent / other.name).readlink() == other, "Independent page lost"
    match kind:
        case "file":
            assert link.read_text(encoding="utf-8") == "keep", (
                "Existing file overwritten"
            )
        case "link":
            assert link.readlink() == Path("missing"), "Dangling link overwritten"
        case _:
            assert not list(link.parent.glob("foo.*")), "Ambiguous page installed"


def test_foreign_links(tmp_path: Path) -> None:
    """Leave matching pre-existing links and user replacements unmanaged."""
    source = _page(tmp_path)
    foreign = tmp_path / "man/man1/foo.1"
    foreign.parent.mkdir(parents=True)
    foreign.symlink_to(source)
    owned = _page(tmp_path, name="owned.1")
    _run(tmp_path)
    replacement = foreign.parent / owned.name
    replacement.unlink()
    replacement.symlink_to("elsewhere")
    source.unlink()
    owned.unlink()
    _run(tmp_path)
    assert foreign.readlink() == source, "Foreign link claimed"
    assert replacement.readlink() == Path("elsewhere"), "Replacement deleted"


def test_escape(tmp_path: Path) -> None:
    """Skip symlinked sources and reject redirected section directories."""
    source = _page(tmp_path)
    source.with_name("bad.1").symlink_to(source)
    (tmp_path / "man").mkdir()
    (tmp_path / "man/man1").symlink_to(tmp_path)
    with pytest.raises(SystemExit):
        _run(tmp_path)
    assert not (tmp_path / "foo.1").exists(), "Section escaped root"
    (tmp_path / "man/man1").unlink()
    _run(tmp_path)
    assert not (tmp_path / "man/man1/bad.1").is_symlink(), "Source symlink followed"


@given(st.integers(1, 9), st.sampled_from(["", ".gz", ".xz", ".bz2", ".zst"]))
def test_sections(section: int, compression: str) -> None:
    """Compression preserves identity and section mismatches are rejected."""
    key = f"example.tool.{section}"
    assert page_key(f"man{section}", key + compression) == key, (
        "Compression changed identity"
    )
    assert page_key("man0", key) is None, "Invalid section accepted"


@pytest.mark.parametrize("bad_manifest", ["symlink", "corrupt"])
def test_invalid_manifest(tmp_path: Path, bad_manifest: str) -> None:
    """Refuse unexpected ownership data before installing any links."""
    _page(tmp_path)
    root = tmp_path / "man"
    root.mkdir()
    manifest = root / ".uv-tools-manpage-discover.json"
    if bad_manifest == "symlink":
        manifest.symlink_to(tmp_path / "missing")
    else:
        manifest.write_text("[42]", encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        _run(tmp_path)
    assert error.value.code == 1, "Invalid manifest accepted"
    assert not (root / "man1").exists(), "Wrote links before validating ownership"
