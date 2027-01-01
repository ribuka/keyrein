"""Waits for the runners of GitHub Actions that share the PC of the desktop tests."""

import math
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import cached_property

from devtools.desktop_tests.gh import gh
from devtools.desktop_tests.outcome import NotRunError

_POLL_SECONDS = 30
#: How many repositories are asked at the same time.
_AT_ONCE = 8
#: How long one answer of GitHub may take. Without a limit, a connection that broke would keep
#: the command waiting past wait_minutes.
_ASK_SECONDS = 30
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
            host: The computer name. A runner belongs to the PC when its name starts with
                this one.
            ask: Runs the GitHub CLI.
        """
        self._host = host.lower()
        self._ask = ask

    def count_busy(self, seconds: float = math.inf) -> int:
        """Ask GitHub how many of them have a job.

        The first time, this looks through every repository that the user administers;
        after that, only through those that have a runner on the PC.

        Args:
            seconds: How long the answers may take together, apart from the search of the
                first time.

        Returns:
            The number.

        Raises:
            NotRunError: When GitHub does not say, or not in time.
        """
        repositories = self._repositories
        end = time.monotonic() + seconds
        return sum(
            sum(self._busy(name, max(0, end - time.monotonic())))
            for name in repositories
        )

    @cached_property
    def _repositories(self) -> list[str]:
        """Find the repositories that have a runner on the PC."""
        names = self._lines("user/repos?per_page=100", _ADMINISTERED)
        with ThreadPoolExecutor(_AT_ONCE) as pool:
            found = pool.map(self._busy, names)
            return [name for name, runners in zip(names, found, strict=True) if runners]

    def _busy(self, repository: str, seconds: float = math.inf) -> list[bool]:
        """Ask for the runners on the PC that serve a repository.

        Args:
            repository: Its owner and name.
            seconds: How long the answer may take, if that is less than usual.

        Returns:
            For each of them, whether it has a job.
        """
        path = f"repos/{repository}/actions/runners?per_page=100"
        runners = (
            line.split(" ", 1) for line in self._lines(path, _NAME_AND_BUSY, seconds)
        )
        return [
            busy == "true"
            for busy, name in runners
            if name.lower().startswith(self._host)
        ]

    def _lines(self, path: str, query: str, seconds: float = math.inf) -> list[str]:
        """Ask GitHub for all pages of something.

        Args:
            path: What to ask for.
            query: Turns the answer into lines, in the language of jq.
            seconds: How long the answer may take, if that is less than usual.

        Returns:
            The lines.
        """
        answer = self._ask(
            *("api", "--paginate", path, "--jq", query),
            seconds=min(seconds, _ASK_SECONDS),
        )
        return answer.splitlines()


def wait_until_idle(
    busy: Callable[[float], int],
    minutes: int,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Return once no runner has a job.

    Args:
        busy: Counts the runners that have one, within the seconds it is given.
        minutes: How long to wait at most.
        clock: Tells the time in seconds.
        sleep: Waits for some seconds.

    Raises:
        NotRunError: When some still have one after that time.
    """
    end = clock() + minutes * 60
    while (left := end - clock()) > 0:
        count = busy(left)
        if not count:
            return
        print(f"waiting: {count} runners are busy", flush=True)
        sleep(min(_POLL_SECONDS, max(0, end - clock())))
    raise NotRunError(f"runners are still busy after {minutes} minutes")
