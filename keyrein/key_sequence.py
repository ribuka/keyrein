"""Sends the items of a list."""

import datetime
from typing import TYPE_CHECKING

from keyrein.keymap_actions import Date, Keystroke, Step, Text

if TYPE_CHECKING:
    from keyhac.core.keymap import Keymap


def _now() -> datetime.datetime:
    """Tell the time.

    Returns:
        The local time.
    """
    return datetime.datetime.now()


class Send:
    """Sends keys and text in one go."""

    def __init__(self, keymap: "Keymap", steps: tuple[Step, ...]) -> None:
        """Keep what to send.

        Args:
            keymap: The engine that sends it.
            steps: What to send, in order.
        """
        self._keymap = keymap
        self._steps = steps

    def __repr__(self) -> str:
        """Describe it for the log and the list of key bindings.

        Returns:
            The keys, and the kinds of the rest. Not the text, which can be private.
        """
        names = [
            step.key if isinstance(step, Keystroke) else type(step).__name__.lower()
            for step in self._steps
        ]
        return f"Send({', '.join(names)})"

    def __call__(self) -> None:
        """Send all of it."""
        with self._keymap.get_input_context() as context:
            for step in self._steps:
                if isinstance(step, Keystroke):
                    context.send_key(step.key)
                elif isinstance(step, Text):
                    context.send_text(step.text)
                elif isinstance(step, Date):
                    context.send_text(_now().strftime(step.format))
