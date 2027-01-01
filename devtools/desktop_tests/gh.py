"""Calls the GitHub CLI."""

import contextlib
import shutil
import subprocess

from devtools.desktop_tests.outcome import NotRunError


def gh(*arguments: str, seconds: float | None = None) -> str:
    """Run it.

    Args:
        *arguments: The subcommand and its arguments.
        seconds: How long it may take; any time when None.

    Returns:
        What it printed.

    Raises:
        NotRunError: When it is not installed, fails, or takes longer.
    """
    # Found by hand: Windows itself looks only for gh.exe, and it can be a gh.cmd.
    program = shutil.which("gh")
    if program is None:
        raise NotRunError("the GitHub CLI (gh) is not installed")
    called = f"gh {' '.join(arguments[:2])}"
    process = subprocess.Popen(
        [program, *arguments],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    )
    try:
        output, error = process.communicate(timeout=seconds)
    except subprocess.TimeoutExpired as expired:
        _end(process)
        raise NotRunError(
            f"{called}: no answer within {seconds:.0f} seconds"
        ) from expired
    if process.returncode:
        raise NotRunError(f"{called}: {error.strip()}")
    return output.strip()


def _end(process: subprocess.Popen[str]) -> None:
    """End a process and those it started.

    A gh.cmd starts the real one, which would go on and keep the output open.

    Args:
        process: The process.
    """
    command = ["taskkill", "/pid", str(process.pid), "/t", "/f"]
    subprocess.run(command, check=False, capture_output=True)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.communicate(timeout=5)
