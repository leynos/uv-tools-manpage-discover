"""Check how default directories are found and how failures are reported."""

import collections.abc as cabc
from pathlib import Path

import pytest

from uv_tools_manpage_discover import locations
from uv_tools_manpage_discover.cli import app


@pytest.mark.parametrize("value", [None, "", "relative/data"])
def test_home_fallback(value: str | None) -> None:
    """Unset, empty and relative XDG paths select the home directory."""
    environ = {} if value is None else {"XDG_DATA_HOME": value}
    manual = locations.manual_directory(environ, Path("/home/me"))
    assert manual == Path("/home/me/.local/share/man"), "Wrong manual root"


@pytest.mark.parametrize("answer", ["", "tools", "/one\n/two"])
def test_invalid_answers(answer: str) -> None:
    """Refuse anything other than one absolute path."""
    with pytest.raises(ValueError, match="invalid path"):
        locations.tool_directory(lambda: answer)


def test_forced_colour(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Get a plain path from the real uv when the caller forces colour."""
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path))
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert locations.tool_directory() == tmp_path, "Path includes styling"


@pytest.fixture
def fake_uv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> cabc.Callable[[str | None], None]:
    """Replace uv with a shell script, or hide it when there is no script.

    Returns
    -------
    Callable[[str | None], None]
        Installer for the replacement.
    """

    def install(script: str | None) -> None:
        """Write the replacement where only this test finds it."""
        if script:
            uv = tmp_path / "bin/uv"
            uv.parent.mkdir()
            uv.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
            uv.chmod(0o755)

    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setattr(locations, "UV_TIMEOUT", 0.5)
    return install


@pytest.mark.parametrize(
    "case",
    [
        ("echo broken >&2; exit 3", "uv tool dir failed: broken"),
        ("echo relative", "invalid path: 'relative'"),
        ("exec /bin/sleep 5", "timed out"),
        (None, "No such file or directory: 'uv'"),
    ],
)
def test_uv_failures(
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
    fake_uv: cabc.Callable[[str | None], None],
    case: tuple[str | None, str],
) -> None:
    """Report an unusable uv on stderr and leave the destination alone."""
    script, message = case
    fake_uv(script)
    with pytest.raises(SystemExit) as error:
        app(["--man-dir", str(tmp_path / "man")])
    assert error.value.code == 1, "Failure went unreported"
    assert message in capfd.readouterr().err, "Cause missing from stderr"
    assert not (tmp_path / "man").exists(), "Wrote links without a tool directory"
