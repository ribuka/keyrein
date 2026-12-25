"""Lets the tap of a key carry a time of its own through the engine's key tables.

The time has to come from the assignment that works at the release, and only the key
tables know which one that is. So it is kept in their values. Each value stays of the
kind the engine and the list of key bindings know, and they treat it as one without a
time.
"""

from collections.abc import Callable
from typing import cast

from desktop_io.key import KeyTable


class TimedTap:
    """What a key table holds for a tap with a time of its own.

    Attributes:
        term_ms: How long the key can be held and still count as tapped.
    """

    term_ms: int


class _TimedKey(TimedTap, str):
    """A key to send."""


class _TimedSecondKeys(TimedTap, KeyTable):
    """The assignments of a second key."""


class _TimedAction(TimedTap):
    """A function to call.

    Attributes:
        action: The function.
    """

    def __init__(self, action: Callable[[], object]) -> None:
        """Keep the function.

        Args:
            action: The function.
        """
        self.action = action
        # The list of key bindings shows it.
        self.__doc__ = action.__doc__

    def __repr__(self) -> str:
        """Describe it for the log and the list of key bindings.

        Returns:
            What the function says of itself.
        """
        return repr(self.action)

    def __call__(self) -> None:
        """Do the action."""
        self.action()


def timed(action: object, term_ms: int) -> TimedTap:
    """Give the action of a tap a time of its own.

    Args:
        action: The value of a key table: a key expression, a key table for the
            second key, or a function.
        term_ms: How long the key can be held and still count as tapped.

    Returns:
        A value of a key table that does the same.
    """
    value: TimedTap
    if isinstance(action, str):
        value = _TimedKey(action)
    elif isinstance(action, KeyTable):
        value = _TimedSecondKeys(action.name)
        value.table = action.table
    else:
        value = _TimedAction(cast("Callable[[], object]", action))
    value.term_ms = term_ms
    return value


def untimed(action: object) -> object:
    """Give what tells how a tap is done.

    Args:
        action: The value of a key table, with a time of its own or without.

    Returns:
        The function itself of one that is wrapped. Anything else keeps its kind.
    """
    return action.action if isinstance(action, _TimedAction) else action
