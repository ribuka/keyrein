"""The git hook that gives a new worktree the user's own files in ``config/``."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _git(folder: Path, *arguments: str) -> str:
    """Run git without the settings of the user or the calling repository.

    Args:
        folder: Where to run it.
        *arguments: The subcommand and its arguments.

    Returns:
        What it wrote to stderr.
    """
    environ = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    environ |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.invalid"]
    result = subprocess.run(
        ["git", *identity, *arguments],
        check=False,
        cwd=folder,
        env=environ,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return result.stderr


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """Make a repository with the hook turned on.

    Returns:
        Its main worktree.
    """
    main = tmp_path / "main worktree"
    shutil.copytree(ROOT / ".githooks", main / ".githooks")
    (main / "config").mkdir()
    for name in (".gitignore", ".gitattributes", "config/keymap.yml"):
        shutil.copy(ROOT / name, main / name)
    _git(main, "init", "-b", "main")
    _git(main, "config", "core.hooksPath", (main / ".githooks").as_posix())
    _git(main, "add", ".")
    _git(main, "commit", "-m", "start")
    return main


def _add_worktree(clone: Path) -> Path:
    """Add a worktree beside the clone.

    Args:
        clone: The main worktree.

    Returns:
        The ``keymap.local.yml`` it has or would have.
    """
    _git(clone, "worktree", "add", "../new", "-b", "new")
    return clone.parent / "new" / "config" / "keymap.local.yml"


@pytest.mark.usefixtures("symlinks_allowed")
def test_a_new_worktree_shares_the_main_ones_own_assignments(clone: Path) -> None:
    """It is a link, so a later edit reaches every worktree."""
    own = clone / "config" / "keymap.local.yml"
    own.write_text("first = 1\n", encoding="utf-8")
    link = _add_worktree(clone)
    own.write_text("second = 2\n", encoding="utf-8")
    assert link.is_symlink()
    assert link.read_text(encoding="utf-8") == "second = 2\n"


@pytest.mark.usefixtures("symlinks_allowed")
def test_a_new_worktree_shares_the_main_ones_development_settings(clone: Path) -> None:
    """They are linked without key assignments of your own beside them."""
    own = clone / "config" / "develop.local.toml"
    own.write_text("first = 1\n", encoding="utf-8")
    assignments = _add_worktree(clone)
    link = assignments.with_name("develop.local.toml")
    assert link.is_symlink()
    assert link.read_text(encoding="utf-8") == "first = 1\n"
    assert not assignments.is_symlink()


def test_nothing_is_linked_when_the_main_worktree_has_none(clone: Path) -> None:
    """A dangling link would hide the shared configuration."""
    link = _add_worktree(clone)
    assert not link.exists()
    assert not link.is_symlink()


def test_a_file_already_there_is_kept(clone: Path) -> None:
    """The hook also runs on every later checkout in the worktree."""
    link = _add_worktree(clone)
    link.write_text("mine = 1\n", encoding="utf-8")
    (clone / "config" / "keymap.local.yml").write_text("theirs = 1\n", encoding="utf-8")
    _git(link.parent, "checkout", "-b", "other")
    assert not link.is_symlink()
    assert link.read_text(encoding="utf-8") == "mine = 1\n"


def test_the_main_worktree_does_not_link_to_itself(clone: Path) -> None:
    """Switching branches there leaves the user's file as it is."""
    own = clone / "config" / "keymap.local.yml"
    own.write_text("mine = 1\n", encoding="utf-8")
    _git(clone, "checkout", "-b", "other")
    assert not own.is_symlink()
    assert own.read_text(encoding="utf-8") == "mine = 1\n"
