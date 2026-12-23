"""Check that ownership records match the links left on disk."""

import contextlib
import errno
import io
import json
import shutil
import tempfile
import typing as typ
from pathlib import Path

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from tests.support import RECORD, page, run, snapshot
from uv_tools_manpage_discover.installer import apply_and_record, plan_links
from uv_tools_manpage_discover.policy import Conflict, Install, Remove

_TOOLS = st.sampled_from(["alpha", "beta"])
_NAMES = st.sampled_from(["foo.1", "foo.1.gz", "bar.1x"])


def _recorded(root: Path) -> set[str]:
    """Read the sources that the manifest claims.

    Returns
    -------
    set[str]
        Owned source paths.
    """
    record = root / "man" / RECORD
    if not record.exists():
        return set()
    return set(json.loads(record.read_text(encoding="utf-8")))


class Lifecycle(RuleBasedStateMachine):
    """Mix tool changes, foreign entries and runs in any order."""

    def __init__(self) -> None:
        """Start with an empty collection and destination."""
        super().__init__()
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.section = self.root / "man/man1"
        self.section.mkdir(parents=True)
        (self.root / "tools").mkdir()
        self.foreign: dict[str, tuple[int, int, str]] = {}

    @typ.override
    def teardown(self) -> None:
        """Delete the collection."""
        shutil.rmtree(self.root)

    def _sync(self, *options: str) -> None:
        """Accept a conflict exit, which these sequences often produce."""
        status = None
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            try:
                run(self.root, *options)
            except SystemExit as error:
                status = error.code
        assert status in {None, 1}, "Unexpected exit status"
        tools = self.root / "tools"
        notice = "" if tools.exists() else f"Tool directory not found: {tools}\n"
        assert errors.getvalue() == notice, "Run failed"

    @rule(tool=_TOOLS, name=_NAMES)
    def install_source(self, tool: str, name: str) -> None:
        """Add or refresh a page in a tool."""
        page(self.root, tool, name)

    @rule(tool=_TOOLS, name=_NAMES)
    def remove_source(self, tool: str, name: str) -> None:
        """Drop a page from a tool."""
        source = self.root / "tools" / tool / "share/man/man1" / name
        source.unlink(missing_ok=True)

    @rule()
    def remove_collection(self) -> None:
        """Drop the tool directory itself."""
        shutil.rmtree(self.root / "tools", ignore_errors=True)

    @rule(name=_NAMES, link=st.booleans())
    def replace_destination(self, name: str, *, link: bool) -> None:
        """Let the user claim a destination, replacing whatever is there."""
        entry = self.section / name
        entry.unlink(missing_ok=True)
        if link:
            entry.symlink_to("elsewhere")
        else:
            entry.write_text("mine", encoding="utf-8")
        self.foreign[name] = snapshot(self.section)[name]

    @rule()
    def preview(self) -> None:
        """Check that a dry run changes nothing."""
        before = snapshot(self.root)
        self._sync("--dry-run")
        assert snapshot(self.root) == before, "Preview wrote to disk"

    @rule()
    def synchronize(self) -> None:
        """Retire only owned links to missing sources, then settle."""
        links = {path: path.readlink() for path in self._managed()}
        owned = _recorded(self.root)
        self._sync()
        for link, source in links.items():
            if not link.is_symlink():
                assert str(source) in owned, "Removed an unowned link"
                assert not source.exists(), "Removed a live link"
        assert {str(path.readlink()) for path in self._managed()} == _recorded(
            self.root
        ), "Manifest differs from the managed links"
        assert all(path.exists() for path in self._managed()), "Stale link retained"
        settled = snapshot(self.root)
        self._sync()
        assert snapshot(self.root) == settled, "Repeated run changed the disk"

    def _managed(self) -> list[Path]:
        """List entries that the user did not create.

        Returns
        -------
        list[Path]
            Links made by the command.
        """
        return [
            path for path in self.section.iterdir() if path.name not in self.foreign
        ]

    @invariant()
    def foreign_entries_survive(self) -> None:
        """User entries keep their identity and content."""
        current = snapshot(self.section)
        assert {name: current.get(name) for name in self.foreign} == self.foreign, (
            "Foreign entry changed"
        )


Lifecycle.TestCase.settings = settings(
    max_examples=40, stateful_step_count=15, deadline=None
)
test_lifecycle_properties = Lifecycle.TestCase


def test_plan_is_a_query(tmp_path: Path) -> None:
    """Planning returns every kind of action without writing."""
    stale = page(tmp_path, name="stale.1")
    run(tmp_path)
    stale.unlink()
    fresh = page(tmp_path, name="fresh.1")
    rivals = (page(tmp_path, "one", "rival.1"), page(tmp_path, "two", "rival.1.gz"))
    before = snapshot(tmp_path)
    plan = plan_links(tmp_path / "tools", tmp_path / "man")
    section = tmp_path / "man/man1"
    removal, installation, conflict = plan.actions
    assert removal == Remove(section / "stale.1", stale), "Stale link not retired"
    assert installation == Install(section / "fresh.1", fresh), "Page not installed"
    assert conflict == Conflict("rival.1", rivals), "Rivals not reported"
    assert snapshot(tmp_path) == before, "Planning wrote to disk"


@pytest.mark.parametrize("name", ["tools", "typo"])
def test_missing_collection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """Retire links once the tools have gone, but not for a mistyped directory."""
    source = page(tmp_path)
    run(tmp_path)
    missing = tmp_path / name
    shutil.rmtree(missing, ignore_errors=True)
    run(tmp_path, tools=name)
    notice = f"Tool directory not found: {missing}\n"
    assert capsys.readouterr().err == notice, "Missing directory went unmentioned"
    links = [link.readlink() for link in (tmp_path / "man/man1").iterdir()]
    assert links == ([] if name == "tools" else [source]), "Wrong links retained"


@pytest.mark.parametrize("kind", ["file", "link", "missing"])
def test_replacement_after_planning_survives(tmp_path: Path, kind: str) -> None:
    """Leave an entry alone if it changed between planning and applying."""
    source = page(tmp_path)
    run(tmp_path)
    source.unlink()
    plan = plan_links(tmp_path / "tools", tmp_path / "man")
    link = tmp_path / "man/man1/foo.1"
    link.unlink()
    match kind:
        case "file":
            link.write_text("mine", encoding="utf-8")
        case "link":
            link.symlink_to("elsewhere")
    before = snapshot(link.parent)
    apply_and_record(plan)
    assert snapshot(link.parent) == before, "Replacement changed"
    assert not _recorded(tmp_path), "Replacement is still owned"


def test_preview_keeps_stale_links(tmp_path: Path) -> None:
    """Only a real run retires a link whose source is missing."""
    source = page(tmp_path)
    run(tmp_path)
    source.unlink()
    before = snapshot(tmp_path)
    run(tmp_path, "--dry-run")
    assert snapshot(tmp_path) == before, "Preview changed a stale link"
    run(tmp_path)
    assert not (tmp_path / "man/man1/foo.1").is_symlink(), "Stale link retained"


@pytest.mark.parametrize(
    ("failure", "status"),
    [(OSError(errno.ENOSPC, "No space left on device"), 1), (KeyboardInterrupt(), 130)],
)
def test_unsaved_links_are_withdrawn(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: BaseException,
    status: int,
) -> None:
    """A later run can still own the pages when the manifest was not saved."""
    foreign = page(tmp_path, name="foreign.1")
    section = tmp_path / "man/man1"
    section.mkdir(parents=True)
    (section / foreign.name).symlink_to(foreign)
    before = snapshot(section)
    source = page(tmp_path)

    def refuse(_path: Path, _target: Path) -> Path:
        """Fail where the manifest would be published."""
        raise failure

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", refuse)
        with pytest.raises(SystemExit) as error:
            run(tmp_path)
    assert error.value.code == status, "Wrong exit status"
    after = snapshot(section)
    assert after[foreign.name] == before[foreign.name], "Foreign link changed"
    assert set(after) == {foreign.name}, "Unowned link left behind"
    assert not list((tmp_path / "man").glob("tmp*")), "Temporary manifest left behind"

    run(tmp_path)
    source.unlink()
    run(tmp_path)
    assert set(snapshot(section)) == {foreign.name}, "Retry did not own its link"


def test_partial_installation_is_recorded(tmp_path: Path) -> None:
    """Links made before a failure stay owned and can be retired."""
    source = page(tmp_path)
    page(tmp_path, name="zoo.3", section="man3")
    obstacle = tmp_path / "man/man3"
    obstacle.parent.mkdir()
    obstacle.write_text("in the way", encoding="utf-8")
    with pytest.raises(SystemExit):
        run(tmp_path)
    assert _recorded(tmp_path) == {str(source)}, "Completed link was not recorded"


def test_failed_removal_stays_owned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stale link that cannot be removed is retired by a later run."""
    source = page(tmp_path)
    run(tmp_path)
    source.unlink()

    def deny(path: Path, *, missing_ok: bool = False) -> None:
        """Refuse the removal.

        Raises
        ------
        PermissionError
            Always.
        """
        del missing_ok
        raise PermissionError(errno.EACCES, "Permission denied", str(path))

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", deny)
        with pytest.raises(SystemExit):
            run(tmp_path)
    assert _recorded(tmp_path) == {str(source)}, "Ownership lost"
    run(tmp_path)
    assert not (tmp_path / "man/man1/foo.1").is_symlink(), "Stale link retained"
