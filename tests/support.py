"""Build isolated uv tool collections and run the command against them."""

from pathlib import Path

from uv_tools_manpage_discover.cli import app

RECORD = ".uv-tools-manpage-discover.json"


def page(
    root: Path, tool: str = "sample", name: str = "foo.1", section: str = "man1"
) -> Path:
    """Supply a package data file.

    Returns
    -------
    Path
        Installed sample source.
    """
    path = root / "tools" / tool / "share/man" / section / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("manual", encoding="utf-8")
    return path


def run(root: Path, *options: str, tools: str = "tools") -> None:
    """Invoke discovery with isolated roots."""
    app(["--tool-dir", str(root / tools), "--man-dir", str(root / "man"), *options])


def snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    """Capture entry identity as well as content so rewrites are visible.

    Returns
    -------
    dict[str, tuple[int, int, str]]
        Inode, modification time and content or link target by relative path.
    """
    entries = {}
    for path in sorted(root.rglob("*")):
        status = path.lstat()
        content = "directory"
        if path.is_symlink():
            content = f"link {path.readlink()}"
        elif path.is_file():
            content = path.read_text(encoding="utf-8")
        entries[str(path.relative_to(root))] = (
            status.st_ino,
            status.st_mtime_ns,
            content,
        )
    return entries
