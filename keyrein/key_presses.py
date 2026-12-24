"""Tells a key that is pressed from one that is only held down.

Windows repeats the press of a key for as long as it is held, and nothing in the
event says that it is a repeat.
"""

import time

#: Windows waits up to a second before the first repeat. A press that comes longer
#: after the one before is a new one: the release was missed, as happens on the
#: screen of Ctrl + Alt + Delete.
_REPEAT_SECONDS = 2.0


class KeyPresses:
    """The keys held down on the keyboard, whatever they are assigned to.

    Attributes:
        is_repeat: Whether the event told last is a press of a key held already.
        count: How many keys were pressed so far, without the repeats.
    """

    def __init__(self) -> None:
        """Start with no key held."""
        self.is_repeat = False
        self.count = 0
        self._pressed_at: dict[int, float] = {}

    def down(self, code: int) -> None:
        """Note a press.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        now = time.monotonic()
        before = self._pressed_at.get(code)
        self.is_repeat = before is not None and now - before <= _REPEAT_SECONDS
        self.count += not self.is_repeat
        self._pressed_at[code] = now

    def up(self, code: int) -> None:
        """Note a release.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        self.is_repeat = False
        self._pressed_at.pop(code, None)
