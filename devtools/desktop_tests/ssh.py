"""Runs the desktop tests on a Windows PC of your own, over SSH.

SSH has no desktop, so remote.ps1 there starts a scheduled task, and the task runs
session.ps1 on the desktop of the user who is signed in.
"""

import base64
import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from devtools.desktop_tests import rdp_window, runners
from devtools.desktop_tests.commit import pack, resolve
from devtools.desktop_tests.outcome import NotRunError, Outcome
from devtools.settings import LOCAL_NAME
from keyhac.platform.win.instance import acquire_instance_lock

_HERE = Path(__file__).parent
#: The ssh and scp of Windows. Those of Git Bash take the C in C:\ for the name of a PC.
_OPENSSH = Path(os.environ["SYSTEMROOT"]) / "System32" / "OpenSSH"
#: The folder on the other PC, in the home of the user.
_FOLDER = "keyrein-desktop"
_LOCK = "keyrein-desktop-tests"
#: What the step Run of remote.ps1 ends with when the session takes no input. pytest uses 0 to 5.
_NO_INPUT = 10
_REQUIRED = ("host", "address", "user", "key", "host_key")

#: Makes the folder, and says whether uv is there.
_FIRST_CONTACT = f"""
$ProgressPreference = 'SilentlyContinue'
New-Item -ItemType Directory -Force "$HOME\\{_FOLDER}\\bin" | Out-Null
"uv=$(Test-Path "$HOME\\{_FOLDER}\\bin\\uv.exe")"
"""


@dataclass(frozen=True)
class Machine:
    """The other PC, and how to get in.

    Attributes:
        host: Its computer name.
        address: Its address.
        user: The user who is signed in there.
        key: The private key that lets you in as that user.
        host_key: Its SSH host key, without a name in front.
    """

    host: str
    address: str
    user: str
    key: Path
    host_key: str

    @classmethod
    def from_settings(cls, settings: Mapping[str, Any]) -> "Machine":
        """Take it from the settings.

        Args:
            settings: The table ``desktop_tests``.

        Returns:
            The PC.

        Raises:
            NotRunError: When a setting is empty or the key is not there.
        """
        missing = [name for name in _REQUIRED if not settings[name]]
        if missing:
            raise NotRunError(f"set {', '.join(missing)} in config/{LOCAL_NAME}")
        key = Path(settings["key"]).expanduser()
        if not key.is_file():
            raise NotRunError(f"no SSH key at {key}")
        return cls(
            settings["host"],
            settings["address"],
            settings["user"],
            key,
            settings["host_key"],
        )


class Connection:
    """Runs commands on the other PC and sends files to it."""

    def __init__(self, machine: Machine, folder: Path) -> None:
        """Prepare the options of ssh; nothing connects yet.

        Args:
            machine: The PC.
            folder: Where to keep a file for as long as this is in use.
        """
        self._machine = machine
        known_hosts = folder / "known_hosts"
        known_hosts.write_text(f"{machine.host} {machine.host_key}\n", encoding="ascii")
        options = {
            "BatchMode": "yes",
            "ConnectTimeout": "10",
            "HostKeyAlias": machine.host,
            "IdentitiesOnly": "yes",
            "LogLevel": "ERROR",
            "ServerAliveInterval": "5",
            "StrictHostKeyChecking": "yes",
            "UserKnownHostsFile": f'"{known_hosts.as_posix()}"',
        }
        self._options = ["-i", str(machine.key)]
        for name, value in options.items():
            self._options += ["-o", f"{name}={value}"]

    def ask(self, script: str) -> str:
        """Run a short PowerShell script.

        Args:
            script: The script.

        Returns:
            What it printed.

        Raises:
            NotRunError: When the PC does not answer or the script fails.
        """
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        result = subprocess.run(
            self._command(f"-EncodedCommand {encoded}"),
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode:
            reason = result.stderr.strip()
            raise NotRunError(f"no answer from {self._machine.host}: {reason}")
        return result.stdout

    def run_step(self, step: str) -> int:
        """Run a step of remote.ps1, and show what it prints.

        Args:
            step: ``Prepare`` or ``Run``.

        Returns:
            Its exit code.
        """
        script = f"-File {_FOLDER}\\remote.ps1 -Step {step}"
        return subprocess.run(self._command(script), check=False).returncode

    def send(self, files: list[Path], folder: str = "") -> None:
        """Copy files to the other PC.

        Args:
            files: The files.
            folder: Where to put them, under the folder of the tests.

        Raises:
            NotRunError: When that fails.
        """
        machine = self._machine
        target = f"{machine.user}@{machine.address}:{_FOLDER}/{folder}"
        command = [
            str(_OPENSSH / "scp.exe"),
            "-q",
            *self._options,
            *map(str, files),
            target,
        ]
        if subprocess.run(command, check=False).returncode:
            raise NotRunError(f"cannot copy files to {machine.host}")

    def _command(self, arguments: str) -> list[str]:
        """Build the call of ssh that runs PowerShell there.

        Args:
            arguments: The arguments of PowerShell that say what to run.

        Returns:
            The program and its arguments.
        """
        machine = self._machine
        powershell = f"powershell -NoProfile -ExecutionPolicy Bypass {arguments}"
        destination = f"{machine.user}@{machine.address}"
        return [
            *(str(_OPENSSH / "ssh.exe"), "-n"),
            *self._options,
            *(destination, powershell),
        ]


def _prepare(
    connection: Connection, repository: Path, commit: str, tests: str, folder: Path
) -> None:
    """Send the commit and make its Python environment ready.

    Args:
        connection: The other PC.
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
    if "uv=True" not in connection.ask(_FIRST_CONTACT):
        uv = shutil.which("uv")
        if uv is None:
            raise NotRunError("uv is not on PATH")
        connection.send([Path(uv)], "bin/uv.exe")
    scripts = [_HERE / "remote.ps1", _HERE / "session.ps1"]
    connection.send([archive, selection, *scripts])
    if connection.run_step("Prepare"):
        raise NotRunError("cannot prepare the environment")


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
        ref: The commit; it does not have to be pushed.
        tests: The tests to run, as for pytest; empty for all.
        settings: The table ``desktop_tests``.

    Returns:
        How they ended.

    Raises:
        NotRunError: When they did not run to the end.
    """
    machine = Machine.from_settings(settings)
    commit = resolve(repository, ref)
    lock = acquire_instance_lock(_LOCK)
    if lock is None:
        raise NotRunError("another run is in progress on this PC")

    def busy() -> int:
        owner = settings["wait_for_runners"]
        return runners.count_busy(owner, machine.host) if owner else 0

    def wait() -> None:
        runners.wait_until_idle(busy, settings["wait_minutes"])

    def attempt() -> int:
        code = connection.run_step("Run")
        if code == _NO_INPUT and rdp_window.refresh(machine.host):
            print("showed the Remote Desktop window anew: once more", flush=True)
            code = connection.run_step("Run")
        return code

    try:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            connection = Connection(machine, folder)
            wait()
            with rdp_window.shown(machine.host):
                _prepare(connection, repository, commit, tests, folder)
                print(f"commit {commit[:7]} on {machine.host}", flush=True)
                return run_tests(attempt, busy, wait)
    finally:
        lock.release()
