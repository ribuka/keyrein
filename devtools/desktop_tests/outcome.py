"""How a run of the desktop tests ends."""

from enum import IntEnum


class Outcome(IntEnum):
    """The exit code of the command."""

    PASSED = 0
    FAILED = 1
    NOT_RUN = 2


class NotRunError(Exception):
    """The tests could not run, which says nothing about the code."""
