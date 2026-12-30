"""Runs the desktop tests on a runner of GitHub, with the workflow ``desktop.yml``."""

import json
import re
from pathlib import Path

from devtools.desktop_tests.commit import git, resolve
from devtools.desktop_tests.gh import gh
from devtools.desktop_tests.outcome import NotRunError, Outcome

_WORKFLOW = "desktop.yml"
_OUTCOMES = {"success": Outcome.PASSED, "failure": Outcome.FAILED}


def pushed_branch(repository: Path, ref: str) -> str:
    """Find the branch on GitHub that holds the commit to test.

    The workflow takes a branch and tests what GitHub has of it, so a commit that is not
    pushed would be left out without a word.

    Args:
        repository: The worktree.
        ref: ``HEAD`` for the current branch, or the name of a branch.

    Returns:
        Its name on GitHub.

    Raises:
        NotRunError: When GitHub has no such branch or another commit on it.
    """
    name = git(repository, "rev-parse", "--abbrev-ref", ref)
    branch = name.removeprefix("origin/")
    if branch in {"", "HEAD"}:
        raise NotRunError(f"GitHub needs a branch, and {ref} is not on one")
    remote = git(repository, "ls-remote", "origin", f"refs/heads/{branch}")
    if remote.split("\t")[0] != resolve(repository, ref):
        raise NotRunError(f"push {branch} first: GitHub does not have this commit")
    return branch


def run(repository: Path, ref: str, tests: str) -> Outcome:
    """Run the workflow and wait for it.

    Args:
        repository: The worktree.
        ref: ``HEAD`` for the current branch, or the name of a branch.
        tests: Has to be empty: the workflow runs all of them.

    Returns:
        How the tests ended.

    Raises:
        NotRunError: When they did not run to the end.
    """
    if tests:
        raise NotRunError('--tests works only with run_on = "ssh"')
    commit = resolve(repository, ref)
    branch = pushed_branch(repository, ref)
    # Where pushed_branch looked. Left to itself, gh may choose another remote.
    origin = ("--repo", git(repository, "remote", "get-url", "origin"))
    started = gh("workflow", "run", _WORKFLOW, "--ref", branch, *origin)
    found = re.search(r"https://\S+/actions/runs/(\d+)", started)
    if found is None:
        raise NotRunError(f"gh did not say which run it started: {started}")
    print(f"{branch}: {found[0]}", flush=True)
    gh("run", "watch", found[1], "--interval", "10", *origin)
    ended = json.loads(
        gh("run", "view", found[1], "--json", "conclusion,headSha", *origin)
    )
    if ended["headSha"] != commit:
        raise NotRunError(
            f"{branch} moved on: GitHub tested {ended['headSha'][:7]}, not {commit[:7]}"
        )
    if ended["conclusion"] not in _OUTCOMES:
        raise NotRunError(f"the run ended as {ended['conclusion']}")
    return _OUTCOMES[ended["conclusion"]]
