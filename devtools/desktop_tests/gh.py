"""Calls the GitHub CLI."""

import shutil
import subprocess
from pathlib import Path

from devtools.desktop_tests.outcome import NotRunError


def gh(*arguments: str, folder: Path | None = None) -> str:
    """Run it.

    Args:
        *arguments: The subcommand and its arguments.
        folder: Where to run it, which tells it the repository.

    Returns:
        What it printed.

    Raises:
        NotRunError: When it is not installed or fails.
    """
    # Found by hand: Windows itself looks only for gh.exe, and it can be a gh.cmd.
    program = shutil.which("gh")
    if program is None:
        raise NotRunError("the GitHub CLI (gh) is not installed")
    result = subprocess.run(
        [program, *arguments],
        check=False,
        cwd=folder,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode:
        raise NotRunError(f"gh {' '.join(arguments[:2])}: {result.stderr.strip()}")
    return result.stdout.strip()
