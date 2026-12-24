"""Keeps what is known of each press of a key, whatever the key is assigned to.

Windows repeats the press of a key for as long as it is held, and nothing in the
event says that it is a repeat. The assignment can be another one by then: of
other modifiers, another window, or a file loaded anew.
"""

import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from desktop_io.platform.base import ImeProvider

#: Windows waits up to a second before the first repeat. A press that comes longer
#: after the one before is a new one: the release was missed, as happens on the
#: screen of Ctrl + Alt + Delete.
_REPEAT_SECONDS = 2.0


class KeyPresses:
    """The keys held down on the keyboard, and the press that came last.

    Attributes:
        is_repeat: Whether the event told last is a press of a key held already.
        ime: The IME of the window that had the focus at the last press that was no
            repeat; None when no window had it.
    """

    def __init__(self) -> None:
        """Start with no key held."""
        self.is_repeat = False
        self.ime: ImeProvider | None = None
        self._pressed_at: dict[int, float] = {}
        self._last: int | None = None
        self._spent: set[int] = set()

    def down(self, code: int) -> None:
        """Note a press.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        now = time.monotonic()
        before = self._pressed_at.get(code)
        self.is_repeat = before is not None and now - before <= _REPEAT_SECONDS
        self._pressed_at[code] = now
        self._last = code
        if not self.is_repeat:
            self._spent.discard(code)

    def up(self, code: int) -> None:
        """Note a release.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        self.is_repeat = False
        self._pressed_at.pop(code, None)
        self._spent.discard(code)

    def spend(self) -> None:
        """Let the key pressed last do nothing more until it is pressed anew."""
        if self._last is not None:
            self._spent.add(self._last)

    @property
    def is_spent(self) -> bool:
        """Whether the key pressed last is to do nothing."""
        return self._last in self._spent
