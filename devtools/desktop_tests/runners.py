"""Waits for the runners of GitHub Actions that share the PC of the desktop tests."""

import time
from collections.abc import Callable

from devtools.desktop_tests.outcome import NotRunError

_POLL_SECONDS = 30
#: Counts the process that a runner has only while it does a job, on Windows and in each WSL
#: distribution that is running. A distribution that cannot be asked counts as idle: a PC
#: without WSL, or without pgrep in it, would otherwise never be free.
_COUNT = """
$ProgressPreference = 'SilentlyContinue'
# Names of distributions in any script; without the mark that UTF8 itself puts in front.
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
$env:WSL_UTF8 = 1
$count = @(Get-Process -ErrorAction Stop | Where-Object Name -eq 'Runner.Worker').Count
if (Get-Command wsl.exe -ErrorAction SilentlyContinue) {
    $running = @(wsl.exe --list --running --quiet)
    if ($LASTEXITCODE -ne 0) { $running = @() }
    foreach ($name in $running | Where-Object { $_.Trim() }) {
        $found = wsl.exe --distribution $name.Trim() --exec pgrep -x Runner.Worker
        $count += @($found | Where-Object { $_ -match '^[0-9]+$' }).Count
    }
}
"$count"
"""


def count_busy(ask: Callable[[str], str]) -> int:
    """Ask the PC how many runners on it have a job, whichever repository they serve.

    Args:
        ask: Runs a PowerShell script on the PC and returns what it printed.

    Returns:
        The number.

    Raises:
        NotRunError: When the answer is not a number.
    """
    answer = ask(_COUNT).strip()
    if not answer.isdecimal():
        raise NotRunError(f"cannot count the busy runners: {answer!r}")
    return int(answer)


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
