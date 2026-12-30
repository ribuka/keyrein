"""Run the tests marked ``desktop`` of a commit, away from the PC you work on.

    uv run -m devtools.desktop_tests [--ref <commit>] [--tests <file or test>]

Changes that are not committed are left out. config/develop.toml says where the tests
run. The exit code is 0 when they pass, 1 when one fails, and 2 when they could not run.
"""

import argparse
import sys
from pathlib import Path

from devtools import settings
from devtools.desktop_tests import github, ssh
from devtools.desktop_tests.outcome import NotRunError, Outcome

ROOT = Path(__file__).resolve().parents[2]


def _parse(arguments: list[str]) -> argparse.Namespace:
    """Read the command line.

    Args:
        arguments: The arguments.

    Returns:
        Their values.
    """
    parser = argparse.ArgumentParser(prog="devtools.desktop_tests")
    parser.add_argument("--ref", default="HEAD", help="the commit to test")
    parser.add_argument("--tests", default="", help="a file or a test, as for pytest")
    return parser.parse_args(arguments)


def main(arguments: list[str]) -> Outcome:
    """Run the tests where the settings say.

    Args:
        arguments: The command line.

    Returns:
        How they ended.
    """
    options = _parse(arguments)
    try:
        table = settings.load()["desktop_tests"]
        where = table["run_on"]
        print(f"run_on = {where}", flush=True)
        if where == "github":
            return github.run(ROOT, options.ref, options.tests)
        if where == "ssh":
            return ssh.run(ROOT, options.ref, options.tests, table)
        raise NotRunError(f'run_on has to be "github" or "ssh", not "{where}"')
    except (NotRunError, settings.SettingsError) as error:
        print(f"NOT RUN: {error}", file=sys.stderr)
        return Outcome.NOT_RUN


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
