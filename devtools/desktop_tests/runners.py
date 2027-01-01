"""Waits for the runners of GitHub Actions that share the PC of the desktop tests."""

import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import cached_property

from devtools.desktop_tests.gh import gh
from devtools.desktop_tests.outcome import NotRunError

_POLL_SECONDS = 30
#: How many repositories are asked at the same time.
_AT_ONCE = 8
#: GitHub tells only an administrator of a repository about its runners.
_ADMINISTERED = ".[] | select(.permissions.admin and (.archived | not)) | .full_name"
_NAME_AND_BUSY = r'.runners[] | "\(.busy) \(.name)"'


class Runners:
    """The runners on one PC, as GitHub knows them.

    The PC itself is not asked: the user of the tests there may not see the processes of
    the user whose WSL holds the runners.
    """

    def __init__(self, host: str, ask: Callable[..., str] = gh) -> None:
        """Prepare to ask; nothing connects yet.

        Args:
            host: The computer name. A runner belongs to the PC when its name is this one,
                alone or with something like ``-1`` after it.
            ask: Runs the GitHub CLI.
        """
        self._on_the_pc = re.compile(rf"{re.escape(host)}(?![a-z0-9])", re.IGNORECASE)
        self._ask = ask

    def count_busy(self) -> int:
        """Ask GitHub how many of them have a job.

        The first time, this looks through every repository that the user administers;
        after that, only through those that have a runner on the PC.

        Returns:
            The number.

        Raises:
            NotRunError: When GitHub does not say.
        """
        return sum(sum(self._busy(name)) for name in self._repositories)

    @cached_property
    def _repositories(self) -> list[str]:
        """Find the repositories that have a runner on the PC."""
        path = "user/repos?per_page=100"
        names = self._ask("api", "--paginate", path, "--jq", _ADMINISTERED).split()
        with ThreadPoolExecutor(_AT_ONCE) as pool:
            found = pool.map(self._busy, names)
            return [name for name, runners in zip(names, found, strict=True) if runners]

    def _busy(self, repository: str) -> list[bool]:
        """Ask for the runners on the PC that serve a repository.

        Args:
            repository: Its owner and name.

        Returns:
            For each of them, whether it has a job.
        """
        path = f"repos/{repository}/actions/runners?per_page=100"
        lines = self._ask("api", "--paginate", path, "--jq", _NAME_AND_BUSY)
        runners = (line.split(" ", 1) for line in lines.splitlines())
        return [busy == "true" for busy, name in runners if self._on_the_pc.match(name)]


def wait_until_idle(
    busy: Callable[[], int],
    minutes: int,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Return once no runner has a job.

    Args:
        busy: Counts the runners that have one.
        minutes: How long to wait at most.
        clock: Tells the time in seconds.
        sleep: Waits for some seconds.

    Raises:
        NotRunError: When some still have one after that time.
    """
    end = clock() + minutes * 60
    while count := busy():
        if clock() >= end:
            raise NotRunError(f"{count} runners are still busy after {minutes} minutes")
        print(f"waiting: {count} runners are busy", flush=True)
        sleep(_POLL_SECONDS)
