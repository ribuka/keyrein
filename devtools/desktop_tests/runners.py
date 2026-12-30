"""Waits for the runners of GitHub Actions that share the PC of the desktop tests."""

import json
import time
from collections.abc import Callable

from devtools.desktop_tests.gh import gh
from devtools.desktop_tests.outcome import NotRunError

_POLL_SECONDS = 30


def count_busy(repository: str, host: str) -> int:
    """Ask GitHub how many runners on the PC have a job.

    Args:
        repository: The repository they belong to, as ``owner/name``.
        host: What their names start with.

    Returns:
        The number.
    """
    answer = gh("api", f"repos/{repository}/actions/runners?per_page=100")
    runners = json.loads(answer)["runners"]
    return sum(runner["busy"] and runner["name"].startswith(host) for runner in runners)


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
