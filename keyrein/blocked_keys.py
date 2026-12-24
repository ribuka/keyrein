"""Keeps a key from the application, its release as well as its press.

The release alone would start a shortcut that works when a key is released.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from keyhac.core.keymap import Keymap


def blocking(keymap: "Keymap", code: int) -> Callable[[], None]:
    """Make the action that keeps a key from the application.

    Args:
        keymap: The engine.
        code: The virtual key code of the key.

    Returns:
        The action for the press; `releasing` gives the one for the release.
    """

    def block() -> None:
        """Take the press."""
        keymap.blocked_keys.add(code)

    return block


def releasing(keymap: "Keymap", code: int) -> Callable[[], None] | None:
    """Answer for the release of a key: a blocked one is kept back as well.

    Windows is asked too. A key it takes for held was let through at some point,
    before a repeat of it was blocked or while the hook was off, and would stay
    held in the application without its release.

    Args:
        keymap: The engine.
        code: The virtual key code of the key.

    Returns:
        What to do, or None to leave the release alone.
    """
    if code not in keymap.blocked_keys:
        return None
    keymap.blocked_keys.remove(code)
    return None if keymap._hook.is_pressed(code) else _do_nothing


def _do_nothing() -> None:
    """Take the key, and send nothing."""
