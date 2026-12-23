"""Exercise the CLI against an isolated uv tool collection."""

from pathlib import Path

import pytest
from pytest_bdd import given as precondition
from pytest_bdd import scenario, then, when

from tests.support import RECORD, page, run, snapshot
from uv_tools_manpage_discover.cli import app


@pytest.fixture
def source(tmp_path: Path) -> Path:
    """Provide one tool with one page.

    Returns
    -------
    Path
        Installed sample source.
    """
    return page(tmp_path)


@scenario("install.feature", "Installation and removal")
def test_lifecycle() -> None:
    """Exercise installation, idempotence and cleanup."""


@precondition("a tool with a section one manual")
def install_tool(tmp_path: Path) -> None:
    """Populate an isolated tool directory."""
    page(tmp_path)


@when("the installer runs twice")
def sync_twice(tmp_path: Path) -> None:
    """Require the second run to leave every entry untouched."""
    run(tmp_path)
    before = snapshot(tmp_path / "man")
    run(tmp_path)
    assert snapshot(tmp_path / "man") == before, "Repeated run changed the disk"


@then("the manual is linked once")
def check_link(tmp_path: Path) -> None:
    """Verify the exact source of the installed manual."""
    link = tmp_path / "man/man1/foo.1"
    assert [entry.name for entry in link.parent.iterdir()] == ["foo.1"], "Extra link"
    assert link.readlink() == tmp_path / "tools/sample/share/man/man1/foo.1", (
        "Wrong provider"
    )


@when("the tool is uninstalled and the installer runs")
def uninstall(tmp_path: Path) -> None:
    """Move the tool outside the collection and synchronize."""
    (tmp_path / "tools/sample").rename(tmp_path / "removed")
    run(tmp_path)


@then("the managed link disappears")
def check_removed(tmp_path: Path) -> None:
    """Reject leftover dangling links."""
    assert not (tmp_path / "man/man1/foo.1").is_symlink(), "Stale link retained"


def test_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    """Use real uv discovery with a custom XDG directory."""
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "tools"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    app(["--dry-run"])
    assert not (tmp_path / "man").exists(), "Preview wrote to disk"
    app([])
    assert (tmp_path / "man/man1/foo.1").readlink() == source, "Incorrect default roots"


@pytest.mark.usefixtures("source")
@pytest.mark.parametrize("kind", ["file", "link", "duplicate", "compressed"])
def test_conflict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    """Keep unrelated destinations and never pick a provider by scan order."""
    other = page(tmp_path, name="zed.1.gz")
    link = tmp_path / "man/man1/foo.1"
    link.parent.mkdir(parents=True)
    match kind:
        case "file":
            link.write_text("keep", encoding="utf-8")
        case "link":
            link.symlink_to("missing")
        case _:
            page(tmp_path, "second", "foo.1.gz" if kind == "compressed" else "foo.1")
    with pytest.raises(SystemExit) as error:
        run(tmp_path)
    assert error.value.code == 1, "Conflict went unreported"
    assert not capsys.readouterr().err, "Installation failed"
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


def test_foreign_links(tmp_path: Path, source: Path) -> None:
    """Leave matching pre-existing links and user replacements unmanaged."""
    foreign = tmp_path / "man/man1/foo.1"
    foreign.parent.mkdir(parents=True)
    foreign.symlink_to(source)
    owned = page(tmp_path, name="owned.1")
    run(tmp_path)
    replacement = foreign.parent / owned.name
    replacement.unlink()
    replacement.symlink_to("elsewhere")
    source.unlink()
    owned.unlink()
    run(tmp_path)
    assert foreign.readlink() == source, "Foreign link claimed"
    assert replacement.readlink() == Path("elsewhere"), "Replacement deleted"


def test_escape(tmp_path: Path, source: Path) -> None:
    """Skip symlinked sources and reject redirected section directories."""
    source.with_name("bad.1").symlink_to(source)
    (tmp_path / "man").mkdir()
    (tmp_path / "man/man1").symlink_to(tmp_path)
    with pytest.raises(SystemExit):
        run(tmp_path)
    assert not (tmp_path / "foo.1").exists(), "Section escaped root"
    (tmp_path / "man/man1").unlink()
    run(tmp_path)
    assert not (tmp_path / "man/man1/bad.1").is_symlink(), "Source symlink followed"


@pytest.mark.usefixtures("source")
@pytest.mark.parametrize("bad_manifest", ["symlink", "corrupt"])
def test_invalid_manifest(tmp_path: Path, bad_manifest: str) -> None:
    """Refuse unexpected ownership data before installing any links."""
    root = tmp_path / "man"
    root.mkdir()
    manifest = root / RECORD
    if bad_manifest == "symlink":
        manifest.symlink_to(tmp_path / "missing")
    else:
        manifest.write_text("[42]", encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        run(tmp_path)
    assert error.value.code == 1, "Invalid manifest accepted"
    assert not (root / "man1").exists(), "Wrote links before validating ownership"


def test_subsection(tmp_path: Path, source: Path) -> None:
    """Link a subsection page beside the plain page of the same name."""
    subsection = page(tmp_path, name="foo.1x.gz")
    run(tmp_path)
    links = {path.readlink() for path in (tmp_path / "man/man1").iterdir()}
    assert links == {source, subsection}, "Subsection page missing"
