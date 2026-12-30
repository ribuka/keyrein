"""The commit to test: which one it is, and its files."""

import os
import subprocess
import tarfile
import tempfile
from pathlib import Path

from devtools.desktop_tests.outcome import NotRunError


def git(repository: Path, *arguments: str, index: Path | None = None) -> str:
    """Run git.

    Args:
        repository: The worktree to run it in.
        *arguments: The subcommand and its arguments.
        index: The index file to use instead of the worktree's own.

    Returns:
        What it printed.

    Raises:
        NotRunError: When git fails.
    """
    environ = dict(os.environ)
    if index is not None:
        environ["GIT_INDEX_FILE"] = str(index)
    result = subprocess.run(
        ["git", *arguments],
        check=False,
        cwd=repository,
        env=environ,
        capture_output=True,
        encoding="utf-8",
    )
    if result.returncode:
        raise NotRunError(f"git {arguments[0]}: {result.stderr.strip()}")
    return result.stdout.strip()


def resolve(repository: Path, ref: str) -> str:
    """Find the commit a name stands for.

    Args:
        repository: A worktree of the repository.
        ref: A branch, a tag, or anything else git knows.

    Returns:
        The full hash of the commit.
    """
    return git(repository, "rev-parse", "--verify", f"{ref}^{{commit}}")


def pack(repository: Path, commit: str, archive: Path) -> None:
    """Write the files of a commit into a tar file.

    ``git archive`` is of no use here: it leaves out tests/, which .gitattributes marks
    ``export-ignore`` for the source code of a release.

    Args:
        repository: The top of a worktree of the repository.
        commit: The commit.
        archive: The tar file to write.
    """
    with tempfile.TemporaryDirectory() as folder:
        index = Path(folder) / "index"
        files = Path(folder) / "files"
        git(repository, "read-tree", commit, index=index)
        prefix = f"--prefix={files.as_posix()}/"
        git(repository, "checkout-index", "--all", prefix, index=index)
        with tarfile.open(archive, "w") as tar:
            tar.add(files, arcname=".")
