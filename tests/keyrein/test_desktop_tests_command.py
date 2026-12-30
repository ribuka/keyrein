"""The command that runs the desktop tests elsewhere (``devtools/desktop_tests/``)."""

import json
import os
import subprocess
import sys
import tarfile
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from devtools.desktop_tests import commit, github, runners, ssh
from devtools.desktop_tests.outcome import NotRunError, Outcome

ROOT = Path(__file__).resolve().parents[2]


def _git(folder: Path, *arguments: str) -> None:
    """Run git as a made-up user.

    Args:
        folder: Where to run it.
        *arguments: The subcommand and its arguments.
    """
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.invalid"]
    command = ["git", *identity, *arguments]
    subprocess.run(command, check=True, cwd=folder, capture_output=True)


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """Make a clone whose branch ``main`` is pushed.

    Returns:
        Its worktree.
    """
    _git(tmp_path, "init", "--bare", "-b", "main", "origin")
    _git(tmp_path, "clone", "origin", "clone")
    clone = tmp_path / "clone"
    (clone / "tests").mkdir()
    (clone / "tests" / "test_日本語.py").write_text("first\n", encoding="utf-8")
    (clone / ".gitattributes").write_text("/tests/ export-ignore\n", encoding="utf-8")
    _git(clone, "add", ".")
    _git(clone, "commit", "-m", "start")
    _git(clone, "push", "origin", "main")
    return clone


def _sequence(*values: int) -> Callable[[], int]:
    """Make a function that returns the given values one after another.

    Args:
        *values: The values; one more call than that is an error.

    Returns:
        The function.
    """
    remaining = iter(values)
    return lambda: next(remaining)


class _Clock:
    """A clock that moves only when someone sleeps."""

    def __init__(self) -> None:
        """Start at zero."""
        self.now = 0.0

    def sleep(self, seconds: float) -> None:
        """Move on.

        Args:
            seconds: By how much.
        """
        self.now += seconds


def test_the_command_starts_in_a_process_of_its_own() -> None:
    """Here, the shared setup has already loaded the modules it needs, in their order."""
    command = [sys.executable, "-m", "devtools.desktop_tests", "--help"]
    result = subprocess.run(command, check=False, cwd=ROOT, capture_output=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("left_behind", [True, False])
def test_only_a_shortcut_that_the_run_left_behind_is_noted(
    tmp_path: Path, left_behind: bool
) -> None:
    """Whatever else is there was made by someone else, and is not deleted later."""
    programs = tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    programs.mkdir(parents=True)
    (programs / "Keyhac test 1.lnk").touch()
    makes = f"open(rf'{programs}\\Keyhac test {{os.getpid()}}.lnk', 'w').close()"
    (tmp_path / "test_it.py").write_text(
        f"import os\ndef test_it():\n    {makes if left_behind else 'pass'}\n",
        encoding="utf-8",
    )
    record = tmp_path / "一覧.txt"
    record.write_text("earlier\n", encoding="utf-8")
    script = ROOT / "devtools" / "desktop_tests" / "run_pytest.py"
    result = subprocess.run(
        [sys.executable, str(script), str(record), "test_it.py"],
        check=False,
        cwd=tmp_path,
        env=os.environ | {"APPDATA": str(tmp_path)},
        capture_output=True,
    )
    assert result.returncode == 0, result.stdout
    made = [str(path) for path in programs.iterdir() if path.stem != "Keyhac test 1"]
    assert len(made) == left_behind
    assert record.read_text(encoding="utf-8").splitlines() == ["earlier", *made]


def test_the_commit_is_sent_with_its_tests_and_without_later_changes(
    clone: Path, tmp_path: Path
) -> None:
    """A release archive leaves tests/ out; this one is made to run them."""
    test = clone / "tests" / "test_日本語.py"
    test.write_text("changed\n", encoding="utf-8")
    archive = tmp_path / "src.tar"
    commit.pack(clone, commit.resolve(clone, "HEAD"), archive)
    with tarfile.open(archive) as tar:
        tar.extractall(tmp_path / "out", filter="data")
    sent = tmp_path / "out" / "tests" / "test_日本語.py"
    assert sent.read_text(encoding="utf-8") == "first\n"
    assert test.read_text(encoding="utf-8") == "changed\n"


def test_an_unknown_commit_is_reported(clone: Path) -> None:
    """Nothing is sent for a name git does not know."""
    with pytest.raises(NotRunError, match="rev-parse"):
        commit.resolve(clone, "missing")


def test_a_pushed_commit_and_its_ancestors_are_on_origin(clone: Path) -> None:
    """The tip of a branch, and an older commit under it."""
    _git(clone, "commit", "--allow-empty", "-m", "later")
    _git(clone, "push", "origin", "main")
    for ref in ("HEAD", "HEAD~1"):
        commit.require_on_origin(clone, commit.resolve(clone, ref))


def test_a_commit_under_a_tip_that_is_not_here_yet_is_on_origin(
    clone: Path, tmp_path: Path
) -> None:
    """Another PC pushed on top of it, and nothing was fetched since."""
    _git(tmp_path, "clone", "origin", "other")
    _git(tmp_path / "other", "commit", "--allow-empty", "-m", "later")
    _git(tmp_path / "other", "push", "origin", "main")
    before = commit.resolve(clone, "origin/main")
    commit.require_on_origin(clone, commit.resolve(clone, "HEAD"))
    assert commit.resolve(clone, "origin/main") == before


def test_a_commit_that_is_not_pushed_is_refused(clone: Path) -> None:
    """The message says what to do next."""
    _git(clone, "commit", "--allow-empty", "-m", "later")
    with pytest.raises(NotRunError, match="push it first.*run_on = .github"):
        commit.require_on_origin(clone, commit.resolve(clone, "HEAD"))


def test_the_commit_of_a_pull_request_is_refused(clone: Path) -> None:
    """Anyone can put one there, also when it is fetched beside the branches."""
    _git(clone, "checkout", "-b", "theirs")
    _git(clone, "commit", "--allow-empty", "-m", "theirs")
    _git(clone, "push", "origin", "HEAD:refs/pull/1/head")
    _git(clone, "fetch", "origin", "refs/pull/*/head:refs/remotes/origin/pr/*")
    with pytest.raises(NotRunError, match="not on a branch of origin"):
        commit.require_on_origin(clone, commit.resolve(clone, "origin/pr/1"))


def test_a_branch_that_origin_no_longer_has_does_not_count(clone: Path) -> None:
    """The local copy of it stays until someone prunes it."""
    _git(clone, "checkout", "-b", "gone")
    _git(clone, "commit", "--allow-empty", "-m", "gone")
    _git(clone, "push", "origin", "gone")
    _git(clone.parent / "origin", "branch", "-D", "gone")
    with pytest.raises(NotRunError, match="not on a branch of origin"):
        commit.require_on_origin(clone, commit.resolve(clone, "origin/gone"))


def test_an_origin_without_branches_has_no_commit(clone: Path) -> None:
    """There is nothing to compare with, which must not pass."""
    _git(clone.parent / "origin", "update-ref", "-d", "refs/heads/main")
    with pytest.raises(NotRunError, match="not on a branch of origin"):
        commit.require_on_origin(clone, commit.resolve(clone, "HEAD"))


@pytest.mark.parametrize("ref", ["HEAD", "main", "origin/main"])
def test_a_pushed_branch_is_given_to_github_by_its_name(clone: Path, ref: str) -> None:
    """The workflow takes the name GitHub knows."""
    assert github.pushed_branch(clone, ref) == "main"


def test_github_is_not_asked_to_test_a_commit_it_does_not_have(clone: Path) -> None:
    """It would test the last pushed one, and the result would look like this one's."""
    _git(clone, "commit", "--allow-empty", "-m", "later")
    with pytest.raises(NotRunError, match="push main first"):
        github.pushed_branch(clone, "HEAD")


def test_github_needs_a_branch(clone: Path) -> None:
    """A commit that is checked out by itself has no name there."""
    _git(clone, "checkout", "--detach")
    with pytest.raises(NotRunError, match="not on one"):
        github.pushed_branch(clone, "HEAD")


@pytest.fixture
def workflow(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Stand in for GitHub: the workflow starts, and ends as the returned values say.

    Returns:
        What GitHub says about the run; each test fills it in.
    """
    ended: dict[str, str] = {}

    def gh(*arguments: str) -> str:
        if arguments[:2] == ("workflow", "run"):
            return "https://github.com/owner/name/actions/runs/123"
        return json.dumps(ended) if arguments[:2] == ("run", "view") else ""

    monkeypatch.setattr(github, "gh", gh)
    return ended


@pytest.mark.parametrize(
    ("conclusion", "expected"),
    [("success", Outcome.PASSED), ("failure", Outcome.FAILED)],
)
def test_the_end_of_the_workflow_is_the_outcome(
    clone: Path, workflow: dict[str, str], conclusion: str, expected: Outcome
) -> None:
    """GitHub tested the commit that was asked for."""
    workflow |= {
        "conclusion": conclusion,
        "headSha": commit.resolve(clone, "HEAD"),
    }
    assert github.run(clone, "HEAD", "") == expected


def test_a_cancelled_workflow_is_not_a_failure(
    clone: Path, workflow: dict[str, str]
) -> None:
    """It says nothing about the code."""
    workflow |= {
        "conclusion": "cancelled",
        "headSha": commit.resolve(clone, "HEAD"),
    }
    with pytest.raises(NotRunError, match="cancelled"):
        github.run(clone, "HEAD", "")


def test_the_result_of_another_commit_is_not_taken(
    clone: Path, workflow: dict[str, str]
) -> None:
    """Someone can push to the branch just before the workflow starts."""
    workflow |= {"conclusion": "success", "headSha": "0" * 40}
    with pytest.raises(NotRunError, match="GitHub tested 0000000"):
        github.run(clone, "HEAD", "")


def test_the_wait_ends_when_the_runners_are_idle() -> None:
    """It asks again until none of them has a job."""
    clock = _Clock()
    busy = _sequence(8, 1, 0)
    runners.wait_until_idle(busy, 20, lambda: clock.now, clock.sleep)
    assert 0 < clock.now < 20 * 60


def test_the_wait_ends_when_the_time_is_up() -> None:
    """The runners may be busy for hours."""
    clock = _Clock()
    with pytest.raises(NotRunError, match="3 runners are still busy after 20"):
        runners.wait_until_idle(lambda: 3, 20, lambda: clock.now, clock.sleep)
    assert clock.now == 20 * 60


@pytest.mark.parametrize(
    ("codes", "busy", "expected"),
    [
        ((0,), (), Outcome.PASSED),
        ((1,), (0,), Outcome.FAILED),
        ((1, 0), (2,), Outcome.PASSED),
        ((1, 1), (2,), Outcome.FAILED),
    ],
)
def test_only_a_failure_on_a_busy_pc_is_tried_once_more(
    codes: tuple[int, ...], busy: tuple[int, ...], expected: Outcome
) -> None:
    """A failure on an idle PC stands, and so does the second one."""
    waits: list[None] = []
    outcome = ssh.run_tests(
        _sequence(*codes), _sequence(*busy), lambda: waits.append(None)
    )
    assert outcome == expected
    assert len(waits) == len(codes) - 1


@pytest.mark.parametrize("code", [2, 5, 255])
def test_tests_that_did_not_run_are_not_a_failure(code: int) -> None:
    """2 comes from remote.ps1, 5 from pytest without a test, 255 from ssh."""
    with pytest.raises(NotRunError, match=str(code)):
        ssh.run_tests(lambda: code, lambda: 0, lambda: None)


@pytest.fixture
def shared_table() -> dict[str, Any]:
    """Read the defaults that are in git.

    Returns:
        The table ``desktop_tests`` of ``config/develop.toml``.
    """
    text = (ROOT / "config" / "develop.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)["desktop_tests"]


def test_the_shared_settings_need_no_pc_of_your_own(
    shared_table: dict[str, Any],
) -> None:
    """They work for anyone, and tell nothing about the PCs of the owner."""
    assert shared_table["run_on"] == "github"
    with pytest.raises(NotRunError, match="host, address, user, key, host_key"):
        ssh.Machine.from_settings(shared_table)


def test_a_commit_that_is_not_on_origin_is_not_sent(
    clone: Path, shared_table: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is refused before anything connects to the other PC."""

    def connect(*_arguments: object) -> None:
        pytest.fail("connected")

    monkeypatch.setattr(ssh, "Connection", connect)
    given = dict.fromkeys(("host", "address", "user", "host_key"), "given")
    _git(clone, "commit", "--allow-empty", "-m", "later")
    key = clone / ".gitattributes"
    with pytest.raises(NotRunError, match="not on a branch of origin"):
        ssh.run(clone, "HEAD", "", shared_table | given | {"key": str(key)})


def test_a_missing_ssh_key_is_reported(
    shared_table: dict[str, Any], tmp_path: Path
) -> None:
    """The message names the path, where a typo shows."""
    given = dict.fromkeys(("host", "address", "user", "host_key"), "given")
    key = tmp_path / "missing"
    with pytest.raises(NotRunError, match="missing"):
        ssh.Machine.from_settings(shared_table | given | {"key": str(key)})
