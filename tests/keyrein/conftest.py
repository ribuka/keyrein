"""Shared setup for keyrein's tests: a named mutex another process holds."""

import os
import signal
import subprocess
import sys
import uuid
from collections.abc import Callable, Iterator

import pytest

_HOLD_MUTEX = """
import os, sys
from keyhac.platform.win.instance import acquire_instance_lock
lock = acquire_instance_lock(sys.argv[1])
print(os.getpid() if lock else "taken", flush=True)
sys.stdin.read()
"""


class MutexHolder:
    """Another process that holds a named mutex, as a running keyrein does."""

    def __init__(self, name: str) -> None:
        """Start the process, and return once it holds the mutex.

        Parameters
        ----------
        name : str
            The name of the mutex.
        """
        self._process = subprocess.Popen(
            [sys.executable, "-c", _HOLD_MUTEX, name],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        assert self._process.stdout is not None
        self._pid = int(self._process.stdout.readline())

    def quit(self) -> None:
        """End the process the normal way, and wait for it."""
        self._process.communicate()

    def kill(self) -> None:
        """End the process with no chance to clean up, and wait for it."""
        # Not Popen.kill(): a venv's python.exe only launches the real one.
        os.kill(self._pid, signal.SIGTERM)
        self._process.communicate()


@pytest.fixture
def mutex_name() -> str:
    """Name a mutex no running keyrein uses.

    Returns
    -------
    str
        A name of this test's own.
    """
    return f"keyrein.pytest.{uuid.uuid4()}"


@pytest.fixture
def hold_mutex(mutex_name: str) -> Iterator[Callable[[], MutexHolder]]:
    """Provide a function that starts a process holding the mutex.

    Yields
    ------
    Callable[[], MutexHolder]
        Starts one. Those left running are ended after the test.
    """
    started: list[MutexHolder] = []

    def hold() -> MutexHolder:
        started.append(MutexHolder(mutex_name))
        return started[-1]

    yield hold
    for holder in started:
        holder.quit()
