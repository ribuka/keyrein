"""The commit to test: which one it is, whether origin has it, and its files."""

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


def _is_on(repository: Path, commit: str, tips: list[str]) -> bool:
    """Say whether a commit is one of the tips or an ancestor of one.

    Args:
        repository: A worktree of the repository.
        commit: The commit.
        tips: The commits to look from. One that is not in the repository counts for nothing.

    Returns:
        True when it is.
    """
    arguments = ["--ignore-missing", "--max-count=1", commit, "--not", *tips]
    return not git(repository, "rev-list", *arguments)


def require_on_origin(repository: Path, commit: str) -> None:
    """Refuse a commit that is not on a branch of origin.

    Only those who may push there can put one on a branch, so this keeps the code of
    someone else's pull request (refs/pull/*) from running on a PC of your own. Origin
    itself is asked: refs/remotes/origin/* may be old, or hold pull requests as well.

    Args:
        repository: A worktree of the repository.
        commit: The full hash of the commit.

    Raises:
        NotRunError: When no branch there has it.
    """
    listed = git(repository, "ls-remote", "--heads", "origin").splitlines()
    tips = [line.split("\t")[0] for line in listed]
    branches = [line.split("\t")[1] for line in listed]
    if _is_on(repository, commit, tips):
        return
    if branches:
        # A tip that is not here yet may still lead to the commit. No local ref changes.
        quietly = ("--quiet", "--no-tags", "--no-write-fetch-head", "--refmap=")
        git(repository, "fetch", *quietly, "origin", *branches)
        if _is_on(repository, commit, tips):
            return
    raise NotRunError(
        f"{commit[:7]} is not on a branch of origin. If it is your own work, push it "
        "first. The code of a pull request from a fork cannot be tested with this command."
    )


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
