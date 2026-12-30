"""Run pytest on the other PC, and note the shortcut that one of the tests makes.

    python run_pytest.py <list file> <arguments of pytest>

``tests/test_win_start_menu.py`` makes ``Keyhac test <process ID>.lnk`` in the Start menu,
and sometimes cannot delete it. session.ps1 deletes what is in the list before the next
run. This process is the one in the name, so nothing that someone else made gets there.
It is sent beside session.ps1, because the commit to test may not have it.
"""

import os
import sys
from pathlib import Path

import pytest


def _run(record: Path, arguments: list[str]) -> int:
    """Run pytest with the shortcut in the list, for as long as that may exist.

    It is there before the run, in case this process does not live to the end.

    Args:
        record: The list, one path a line.
        arguments: The arguments of pytest.

    Returns:
        The exit code of pytest.
    """
    programs = Path(os.environ["APPDATA"], "Microsoft/Windows/Start Menu/Programs")
    shortcut = programs / f"Keyhac test {os.getpid()}.lnk"
    if shortcut.exists():
        return pytest.main(arguments)
    before = record.read_text(encoding="utf-8")
    record.write_text(f"{before}{shortcut}\n", encoding="utf-8")
    code = pytest.main(arguments)
    if not shortcut.exists():
        record.write_text(before, encoding="utf-8")
    return code


if __name__ == "__main__":
    # As `python -m pytest` does. It is the folder of this file otherwise.
    sys.path[0] = os.getcwd()
    sys.exit(_run(Path(sys.argv[1]), sys.argv[2:]))
