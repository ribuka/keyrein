"""The command that runs the desktop tests elsewhere (``devtools/desktop_tests/``)."""

import base64
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import tomllib
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from devtools.desktop_tests import commit, github, ssh
from devtools.desktop_tests.gh import gh
from devtools.desktop_tests.outcome import NotRunError, Outcome
from devtools.desktop_tests.runners import Runners, wait_until_idle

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
    """The message says what to do next, and suggests nothing that is refused as well."""
    _git(clone, "commit", "--allow-empty", "-m", "later")
    with pytest.raises(
        NotRunError, match="push it first.*from a fork cannot be tested"
    ) as refused:
        commit.require_on_origin(clone, commit.resolve(clone, "HEAD"))
    assert "run_on" not in str(refused.value)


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


def _github(runners: dict[str, list[str]]) -> Callable[..., str]:
    """Make a function that answers as the GitHub CLI does.

    Args:
        runners: For each repository, its runners as ``<busy> <name>``. It can be changed
            between two calls.

    Returns:
        Takes the arguments of ``gh`` and returns what it printed.
    """

    def ask(*arguments: str, **_options: object) -> str:
        path = next(x for x in arguments if x.startswith(("user/", "repos/")))
        if path.startswith("user/repos"):
            return "\n".join(runners)
        name = path.removeprefix("repos/").partition("/actions/runners")[0]
        return "\n".join(runners[name])

    return ask


@pytest.mark.parametrize(
    ("repositories", "expected"),
    [
        ({}, 0),
        ({"me/none": []}, 0),
        ({"me/one": ["false my-pc-1"]}, 0),
        ({"me/one": ["true my-pc"]}, 1),
        ({"me/one": ["true MY-PC-1", "false my-pc-2", "true my-pc-3"]}, 2),
        ({"me/one": ["true my-pc-1"], "me/none": [], "org/two": ["true my-pc_b"]}, 2),
        ({"me/one": ["true my-pc01"]}, 1),
        ({"me/one": ["true other", "true not-my-pc", "true my-p"]}, 0),
        ({"me/one": ["true my-pc の 1 番"]}, 1),
    ],
)
def test_the_busy_runners_of_the_pc_are_counted_in_every_repository(
    repositories: dict[str, list[str]], expected: int
) -> None:
    """A runner is known by its name, which starts with that of its PC."""
    assert Runners("my-pc", _github(repositories)).count_busy() == expected


def test_each_count_is_a_new_one() -> None:
    """The wait would never end with the first answer."""
    repositories = {"me/one": ["true my-pc-1", "true my-pc-2"], "me/none": []}
    runners = Runners("my-pc", _github(repositories))
    assert runners.count_busy() == 2
    repositories["me/one"] = ["false my-pc-1", "true my-pc-2"]
    assert runners.count_busy() == 1


def test_no_answer_of_github_is_not_taken_for_idle() -> None:
    """A failure on a busy PC would pass for a bug."""

    def ask(*_arguments: str, **_options: object) -> str:
        raise NotRunError("gh api: offline")

    with pytest.raises(NotRunError, match="offline"):
        Runners("my-pc", ask).count_busy()


def test_a_github_cli_that_does_not_answer_is_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It can be a gh.cmd, whose child would keep the output open."""
    sleep = f'@"{sys.executable}" -c "import time; time.sleep(60)"\n'
    (tmp_path / "gh.cmd").write_text(sleep, encoding="utf-8")
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    start = time.monotonic()
    with pytest.raises(NotRunError, match="gh api user: no answer within 1 seconds"):
        gh("api", "user", seconds=1)
    assert time.monotonic() - start < 30


#: Stands in for the scheduled tasks of Windows, with GetTask as the body of a method in C#.
_TASKS = """
Add-Type -TypeDefinition @'
public class Tasks {{
    public int State;
    public void Connect() {{ }}
    public Tasks GetFolder(string path) {{ return this; }}
    public Tasks GetTask(string name) {{ {body} }}
}}
'@
function New-Object {{ [Tasks]::new() }}
{before}
& '{script}' -Remove
exit $LASTEXITCODE
"""


def _remove_a_run(
    top: Path, body: str, before: str = ""
) -> tuple[subprocess.CompletedProcess[str], Path]:
    """Let remote.ps1 delete the folder of a run, on a PC with other scheduled tasks.

    Args:
        top: Where to put what the other PC has in the home of the user.
        body: What GetTask does, in C#.
        before: What happens on that PC before, in PowerShell. ``{name}`` is the name of
            the task.

    Returns:
        How remote.ps1 ended, and the folder.
    """
    folder = top / "runs" / "1"
    folder.mkdir(parents=True)
    script = folder / "remote.ps1"
    source = ROOT / "devtools" / "desktop_tests" / "remote.ps1"
    # Another name than that of a real run, which may be in progress on this PC.
    name = f"keyrein-test-{uuid.uuid4().hex}"
    text = source.read_text(encoding="utf-8").replace("keyrein-desktop-tests", name)
    script.write_text(text, encoding="utf-8")
    before = before.replace("{name}", name)
    command = _TASKS.format(body=body, script=script, before=before)
    encoded = base64.b64encode(command.encode("utf-16-le")).decode("ascii")
    powershell = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass"]
    result = subprocess.run(
        [*powershell, "-EncodedCommand", encoded],
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        # remote.ps1 changes the code page, which belongs to the console.
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return result, folder


@pytest.mark.parametrize(
    "body",
    [
        "throw new System.IO.FileNotFoundException();",
        "return new Tasks { State = 3 };",
    ],
    ids=["no task", "ready"],
)
def test_the_folder_of_a_run_that_ended_is_deleted(tmp_path: Path, body: str) -> None:
    """Before the first run there is no task."""
    result, folder = _remove_a_run(tmp_path, body)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not folder.exists()


@pytest.mark.parametrize("state", [2, 4], ids=["queued", "running"])
def test_the_folder_of_a_run_in_progress_stays(tmp_path: Path, state: int) -> None:
    """The task goes on when the connection breaks."""
    body = f"return new Tasks {{ State = {state} }};"
    result, folder = _remove_a_run(tmp_path, body)
    assert result.returncode == 2
    assert "another run is in progress" in result.stdout
    assert folder.exists()


@pytest.mark.parametrize("access", ["Allow", "Deny"])
def test_one_run_at_a_time_whoever_started_the_other(
    tmp_path: Path, access: str
) -> None:
    """The mutex of another user refuses this one."""
    hold = f"""
    $rights = [Security.AccessControl.MutexSecurity]::new()
    $everyone = [Security.Principal.SecurityIdentifier]::new('S-1-1-0')
    $rights.AddAccessRule([Security.AccessControl.MutexAccessRule]::new(
        $everyone, 'FullControl', '{access}'))
    $new = $false
    $other = [Threading.Mutex]::new($false, 'Global\\{{name}}', [ref]$new, $rights)
    if (!$new) {{ throw 'the mutex was there before' }}
    """
    body = "throw new System.IO.FileNotFoundException();"
    result, folder = _remove_a_run(tmp_path, body, hold)
    assert result.returncode == 2
    assert "another run is in progress" in result.stdout
    assert folder.exists()


def test_a_task_that_cannot_be_read_is_not_taken_for_none(tmp_path: Path) -> None:
    """Windows refuses to show that of another user, whose run may be in progress."""
    body = 'throw new System.UnauthorizedAccessException("refused");'
    result, folder = _remove_a_run(tmp_path, body)
    assert result.returncode == 2
    assert "another user may have made" in result.stdout
    assert "refused" in result.stdout
    assert folder.exists()


def test_an_environment_that_cannot_be_made_is_reported(tmp_path: Path) -> None:
    """session.ps1 ends before it touches the desktop, and keeps what uv printed."""
    run = tmp_path / "runs" / "1"
    run.mkdir(parents=True)
    (run / "tests.txt").write_text("", encoding="utf-8")
    (tmp_path / "current.txt").write_text("1", encoding="utf-8")
    (tmp_path / "src").mkdir()
    # Without this file, uv would look for a project in the folders above.
    (tmp_path / "src" / "pyproject.toml").write_text("broken", encoding="utf-8")
    (tmp_path / "bin").mkdir()
    uv = shutil.which("uv")
    assert uv
    shutil.copy(uv, tmp_path / "bin" / "uv.exe")
    source = ROOT / "devtools" / "desktop_tests" / "session.ps1"
    script = shutil.copy(source, tmp_path)
    powershell = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass"]
    subprocess.run(
        [*powershell, "-File", str(script)],
        check=True,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    result = (run / "result.txt").read_text(encoding="utf-8").strip()
    assert result == "uv sync failed"
    assert "TOML parse error" in (run / "output.log").read_text(encoding="utf-8")


def test_the_wait_ends_when_the_runners_are_idle() -> None:
    """It asks again until none of them has a job."""
    clock = _Clock()
    busy = _sequence(8, 1, 0)
    wait_until_idle(busy, 20, lambda: clock.now, clock.sleep)
    assert 0 < clock.now < 20 * 60


def test_the_wait_ends_when_the_time_is_up() -> None:
    """The runners may be busy for hours."""
    clock = _Clock()
    with pytest.raises(NotRunError, match="still busy after 20"):
        wait_until_idle(lambda: 3, 20, lambda: clock.now, clock.sleep)
    assert clock.now == 20 * 60


def _slow_answers(
    clock: _Clock, *answers: int
) -> tuple[Callable[[], int], list[float]]:
    """Make a count of the busy runners that takes 20 seconds.

    Args:
        clock: Moves on with each count.
        *answers: What the counts give.

    Returns:
        The function, and a list that gets the time at which each count starts.
    """
    starts: list[float] = []
    answer = _sequence(*answers)

    def busy() -> int:
        starts.append(clock.now)
        clock.now += 20
        return answer()

    return busy, starts


def test_no_count_starts_after_the_time_is_up() -> None:
    """The pause between two counts can end after it."""
    clock = _Clock()
    busy, starts = _slow_answers(clock, 1, 1)
    with pytest.raises(NotRunError, match="still busy after 1 "):
        wait_until_idle(busy, 1, lambda: clock.now, clock.sleep)
    assert starts == [0, 50]


def test_an_answer_that_comes_after_the_time_is_up_still_counts() -> None:
    """The PC is idle, so there is no reason to give up."""
    clock = _Clock()
    busy, starts = _slow_answers(clock, 1, 0)
    wait_until_idle(busy, 1, lambda: clock.now, clock.sleep)
    assert starts == [0, 50]
    assert clock.now == 70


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
    clone: Path, shared_table: dict[str, Any]
) -> None:
    """They work for anyone, and tell nothing about the PCs of the owner."""
    assert shared_table == {"run_on": "github", "host": "", "wait_minutes": 20}
    with pytest.raises(NotRunError, match=r"set host in config/develop\.local\.toml"):
        ssh.run(clone, "HEAD", "", shared_table)


def test_a_commit_that_is_not_on_origin_is_not_sent(
    clone: Path, shared_table: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is refused before anything connects to the other PC."""

    def connect(*_arguments: object) -> None:
        pytest.fail("connected")

    monkeypatch.setattr(ssh, "Connection", connect)
    _git(clone, "commit", "--allow-empty", "-m", "later")
    with pytest.raises(NotRunError, match="not on a branch of origin"):
        ssh.run(clone, "HEAD", "", shared_table | {"host": "given"})


@pytest.mark.parametrize(
    "text",
    [
        "Host my-pc\n  HostName 192.0.2.1\n",
        "Host my-pc\n  HostName my-pc\n",
        "LogLevel QUIET\nHost my-pc\n",
        "Host other\n  User a\nHost my-*\n  User b\n",
        "Host *\n  User a\n  ForwardAgent yes\nHost my-pc\n  Port 2222\n",
    ],
)
def test_a_pc_with_an_entry_of_ssh_is_accepted(tmp_path: Path, text: str) -> None:
    """Whatever it says, also when that is what ssh does without it."""
    config = tmp_path / "config"
    config.write_text(text, encoding="utf-8")
    ssh.require_entry("my-pc", config)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Host other\n  HostName 192.0.2.1\n",
        "Host my-pc\n  HostName 192.0.2.1\n",
        "Host * !My-PC\n  User a\nHost *\n  User My-PC-user\n  HostName %h.lan\n",
        "User a\nHost ?????\n  User b\n",
    ],
)
def test_a_pc_without_an_entry_of_ssh_is_refused(tmp_path: Path, text: str) -> None:
    """Ssh would take the name for an address, and may even get in.

    It compares the names with their case.
    """
    config = tmp_path / "config"
    config.write_text(text, encoding="utf-8")
    with pytest.raises(NotRunError, match="no Host My-PC in"):
        ssh.require_entry("My-PC", config)


def test_an_entry_for_everyone_on_this_pc_is_not_enough(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The user did not choose that PC for the tests."""
    shared = tmp_path / "ssh" / "ssh_config"
    shared.parent.mkdir()
    shared.write_text("Host my-pc\n  HostName 192.0.2.1\n", encoding="utf-8")
    config = tmp_path / "config"
    config.write_text("Host *\n  User a\n", encoding="utf-8")
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))
    with pytest.raises(NotRunError, match="no Host my-pc in"):
        ssh.require_entry("my-pc", config)


def test_missing_settings_of_ssh_are_reported(tmp_path: Path) -> None:
    """The user has never written any."""
    with pytest.raises(NotRunError, match="cannot read.*config"):
        ssh.require_entry("my-pc", tmp_path / "config")


def test_a_configuration_that_ssh_cannot_read_is_reported(tmp_path: Path) -> None:
    """The message of ssh names the line."""
    config = tmp_path / "config"
    config.write_text("Host my-pc\n  Unknown yes\n", encoding="utf-8")
    with pytest.raises(NotRunError, match="cannot read.*line 2") as refused:
        ssh.require_entry("my-pc", config)
    assert "debug" not in str(refused.value)


def test_nothing_is_sent_to_a_pc_without_an_entry(
    clone: Path,
    shared_table: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The command ends before it connects."""
    config = tmp_path / ".ssh" / "config"
    config.parent.mkdir()
    config.write_text("Host other\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    def connect(*_arguments: object) -> None:
        pytest.fail("connected")

    monkeypatch.setattr(ssh, "Connection", connect)
    with pytest.raises(NotRunError, match="no Host my-pc in"):
        ssh.run(clone, "HEAD", "", shared_table | {"host": "my-pc"})


class _Pc:
    """Stands in for the connection to a PC where the tests pass."""

    def __init__(self, *_arguments: object) -> None:
        """Connect to nothing."""
        self.ran: list[str] = []

    def ask(self, _script: str) -> str:
        """Answer that uv is there.

        Returns:
            What the script would print.
        """
        return "uv=True"

    def send(self, _files: list[Path], _folder: str) -> None:
        """Take the files."""

    def run_file(self, path: str) -> int:
        """Note the file.

        Args:
            path: The file and its arguments.

        Returns:
            The exit code of tests that pass.
        """
        self.ran.append(path)
        return 0


def test_the_tests_start_while_the_pc_is_busy(
    clone: Path,
    shared_table: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Only a failure is worth waiting for the jobs to end."""
    config = tmp_path / ".ssh" / "config"
    config.parent.mkdir()
    config.write_text("Host my-pc\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    # Another name than that of a real run, which may be in progress on this PC.
    monkeypatch.setattr(ssh, "_LOCK", f"keyrein-test-{tmp_path.name}")
    monkeypatch.setattr(ssh.rdp_window, "shown", contextlib.nullcontext)
    monkeypatch.setattr(Runners, "count_busy", lambda _self: 8)

    def wait(*_arguments: object) -> None:
        pytest.fail("waited")

    monkeypatch.setattr(ssh, "wait_until_idle", wait)
    pc = _Pc()
    monkeypatch.setattr(ssh, "Connection", lambda *_arguments: pc)
    outcome = ssh.run(clone, "HEAD", "", shared_table | {"host": "my-pc"})
    assert outcome == Outcome.PASSED
    assert [path.split("/")[-1] for path in pc.ran] == [
        "remote.ps1",
        "remote.ps1 -Remove",
    ]


def test_only_the_name_of_the_pc_is_given_and_its_key_has_to_be_known(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The rest is in the settings that were checked, which must not turn these off."""
    commands: list[list[str]] = []

    def run(command: list[str], **_options: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    config = tmp_path / "config"
    connection = ssh.Connection("my-pc", config)
    connection.ask("'hello'")
    connection.run_file("folder/remote.ps1")
    connection.send([tmp_path / "src.tar"], "folder")
    assert [command[-2] for command in commands[:2]] == ["my-pc", "my-pc"]
    assert commands[2][-1] == "my-pc:folder/"
    for command in commands:
        assert "-i" not in command
        assert command[command.index("-F") + 1] == str(config)
        assert {"StrictHostKeyChecking=yes", "BatchMode=yes"} <= set(command)


def test_a_pc_that_does_not_answer_in_time_is_reported(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """It would keep the command waiting for good."""

    def run(command: list[str], *, timeout: float, **_options: object) -> None:
        raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(NotRunError, match="no answer from my-pc within 60 seconds"):
        ssh.Connection("my-pc", tmp_path / "config").ask("'hello'")
