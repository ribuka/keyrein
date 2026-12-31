"""Runs the desktop tests on a Windows PC of your own, over SSH.

SSH has no desktop, so remote.ps1 there starts a scheduled task, and the task runs
session.ps1 on the desktop of the user who is signed in.
"""

import base64
import contextlib
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from devtools.desktop_tests import rdp_window, runners
from devtools.desktop_tests.commit import pack, require_on_origin, resolve
from devtools.desktop_tests.outcome import NotRunError, Outcome
from devtools.settings import LOCAL_NAME
from keyhac.platform.win.instance import acquire_instance_lock

_HERE = Path(__file__).parent
#: The ssh and scp of Windows. Those of Git Bash take the C in C:\ for the name of a PC.
_OPENSSH = Path(os.environ["SYSTEMROOT"]) / "System32" / "OpenSSH"
#: The folder on the other PC, in the home of the user.
_FOLDER = "keyrein-desktop"
_LOCK = "keyrein-desktop-tests"
#: What remote.ps1 ends with when the session takes no input. pytest uses 0 to 5.
_NO_INPUT = 10
#: What runs on the other PC, sent with every run.
_SENT = ("remote.ps1", "session.ps1")
#: How long a short script may take. Without a limit, a WSL that hangs there would keep the
#: command waiting past wait_minutes.
_ASK_SECONDS = 60
#: These win over the settings of ssh of the user, which say where the PC is and how to get in.
_OPTIONS = {
    "BatchMode": "yes",
    "ConnectTimeout": "10",
    "LogLevel": "ERROR",
    "ServerAliveInterval": "5",
    "StrictHostKeyChecking": "yes",
}


def require_entry(host: str, config: Path) -> None:
    """Make sure that the user has a ``Host`` for a PC.

    Without one, ssh takes the name for an address and the user of this PC for the one
    there, which can lead into a PC that nobody chose for the tests.

    Args:
        host: The name of the PC.
        config: The settings of ssh of the user. Those for everyone on this PC do not count.

    Raises:
        NotRunError: When there is none, apart from those that go for every PC, or when ssh
            cannot read the settings.
    """
    # -G prints the settings without connecting, -v names each Host that applies, and -F
    # leaves out the settings for everyone on this PC.
    result = subprocess.run(
        [str(_OPENSSH / "ssh.exe"), "-v", "-G", "-F", str(config), host],
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode:
        # Without the lines that -v adds.
        lines = result.stderr.splitlines()
        reason = "; ".join(x for x in lines if not x.startswith(("debug", "OpenSSH")))
        raise NotRunError(f"cannot read ~/.ssh/config: {reason}")
    applied = re.findall(r": Applying options for (\S+)", result.stderr)
    if not any(pattern.strip("*?") for pattern in applied):
        raise NotRunError(f"no Host {host} in ~/.ssh/config")


class Connection:
    """Runs commands on the other PC and sends files to it."""

    def __init__(self, host: str, config: Path) -> None:
        """Prepare the options of ssh; nothing connects yet.

        Args:
            host: The name of the PC in the settings.
            config: The settings of ssh, the same as for ``require_entry``. Left to itself,
                ssh may read others: it does not look at USERPROFILE to find them.
        """
        self._host = host
        self._options = ["-F", str(config)]
        for name, value in _OPTIONS.items():
            self._options += ["-o", f"{name}={value}"]

    def ask(self, script: str) -> str:
        """Run a short PowerShell script.

        Args:
            script: The script.

        Returns:
            What it printed.

        Raises:
            NotRunError: When the PC does not answer in time or the script fails.
        """
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        try:
            result = subprocess.run(
                self._command(f"-EncodedCommand {encoded}"),
                check=False,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=_ASK_SECONDS,
            )
        except subprocess.TimeoutExpired as error:
            raise NotRunError(
                f"no answer from {self._host} within {_ASK_SECONDS} seconds"
            ) from error
        if result.returncode:
            reason = result.stderr.strip()
            raise NotRunError(f"no answer from {self._host}: {reason}")
        return result.stdout

    def run_file(self, path: str) -> int:
        """Run a PowerShell file that is there, and show what it prints.

        Args:
            path: The file, from the home of the user, and its arguments.

        Returns:
            Its exit code.
        """
        return subprocess.run(self._command(f"-File {path}"), check=False).returncode

    def send(self, files: list[Path], folder: str) -> None:
        """Copy files to the other PC.

        Args:
            files: The files.
            folder: Where to put them, from the home of the user.

        Raises:
            NotRunError: When that fails.
        """
        command = [
            str(_OPENSSH / "scp.exe"),
            "-q",
            *self._options,
            *map(str, files),
            f"{self._host}:{folder}/",
        ]
        if subprocess.run(command, check=False).returncode:
            raise NotRunError(f"cannot copy files to {self._host}")

    def _command(self, arguments: str) -> list[str]:
        """Build the call of ssh that runs PowerShell there.

        Args:
            arguments: The arguments of PowerShell that say what to run.

        Returns:
            The program and its arguments.
        """
        powershell = f"powershell -NoProfile -ExecutionPolicy Bypass {arguments}"
        return [
            *(str(_OPENSSH / "ssh.exe"), "-n"),
            *self._options,
            *(self._host, powershell),
        ]


class RemoteRun:
    """The folder on the other PC that holds the files of one run.

    Each run has its own, so that nothing it sends or reads belongs to another one.
    remote.ps1 lets one run at a time past that.
    """

    def __init__(self, connection: Connection) -> None:
        """Make the folder.

        Args:
            connection: The other PC.
        """
        self._connection = connection
        self._folder = f"{_FOLDER}/runs/{uuid.uuid4().hex}"
        answer = connection.ask(
            f'New-Item -ItemType Directory -Force "$HOME/{self._folder}" | Out-Null\n'
            f'"uv=$(Test-Path "$HOME/{_FOLDER}/bin/uv.exe")"'
        )
        self._has_uv = "uv=True" in answer
        self._sent = False

    def send(self, repository: Path, commit: str, tests: str, folder: Path) -> None:
        """Send all that the run needs.

        Args:
            repository: The top of the worktree.
            commit: The commit to test.
            tests: The tests to run; empty for all.
            folder: Where to write the files to send.

        Raises:
            NotRunError: When that fails.
        """
        archive = folder / "src.tar"
        pack(repository, commit, archive)
        selection = folder / "tests.txt"
        selection.write_text(tests, encoding="utf-8")
        files = [archive, selection, *(_HERE / name for name in _SENT)]
        if not self._has_uv:
            uv = shutil.which("uv")
            if uv is None:
                raise NotRunError("uv is not on PATH")
            files.append(Path(uv))
        self._connection.send(files, self._folder)
        self._sent = True

    def run(self) -> int:
        """Run the tests.

        Returns:
            The exit code of remote.ps1.
        """
        return self._connection.run_file(f"{self._folder}/remote.ps1")

    def remove(self) -> None:
        """Delete the folder, unless something there may still use it.

        The tests go on when the connection breaks. remote.ps1 knows whether they do, and
        when the folder stays, a run on a later day deletes it.
        """
        if self._sent:
            self._connection.run_file(f"{self._folder}/remote.ps1 -Remove")
            return
        # Nothing has started, and remote.ps1 may not be there.
        with contextlib.suppress(NotRunError):
            self._connection.ask(f'Remove-Item -Recurse -Force "$HOME/{self._folder}"')


def run_tests(
    attempt: Callable[[], int], busy: Callable[[], int], wait: Callable[[], None]
) -> Outcome:
    """Run the tests, and once more when a busy PC may have made them fail.

    Args:
        attempt: Runs them and returns the exit code.
        busy: Counts the runners on the PC that have a job.
        wait: Returns once none of them has one.

    Returns:
        How they ended.

    Raises:
        NotRunError: When they did not run to the end.
    """
    code = attempt()
    if code == Outcome.FAILED and busy():
        print("failed while the PC was busy: once more when it is idle", flush=True)
        wait()
        code = attempt()
    if code not in {Outcome.PASSED, Outcome.FAILED}:
        raise NotRunError(f"the tests did not run to the end (exit code {code})")
    return Outcome(code)


def run(repository: Path, ref: str, tests: str, settings: Mapping[str, Any]) -> Outcome:
    """Send a commit to the other PC and run its tests there.

    Args:
        repository: The top of the worktree.
        ref: The commit, which has to be on a branch of origin.
        tests: The tests to run, as for pytest; empty for all.
        settings: The table ``desktop_tests``.

    Returns:
        How they ended.

    Raises:
        NotRunError: When they did not run to the end.
    """
    host = settings["host"]
    if not host:
        raise NotRunError(f"set host in config/{LOCAL_NAME}")
    commit = resolve(repository, ref)
    require_on_origin(repository, commit)
    config = Path.home() / ".ssh" / "config"
    require_entry(host, config)
    lock = acquire_instance_lock(_LOCK)
    if lock is None:
        raise NotRunError("another run is in progress on this PC")
    connection = Connection(host, config)

    def busy() -> int:
        return runners.count_busy(connection.ask)

    def wait() -> None:
        runners.wait_until_idle(busy, settings["wait_minutes"])

    def attempt(remote: RemoteRun) -> int:
        code = remote.run()
        if code == _NO_INPUT and rdp_window.refresh(host):
            print("showed the Remote Desktop window anew: once more", flush=True)
            code = remote.run()
        return code

    try:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            wait()
            remote = RemoteRun(connection)
            try:
                remote.send(repository, commit, tests, folder)
                print(f"commit {commit[:7]} on {host}", flush=True)
                with rdp_window.shown(host):
                    return run_tests(lambda: attempt(remote), busy, wait)
            finally:
                remote.remove()
    finally:
        lock.release()
