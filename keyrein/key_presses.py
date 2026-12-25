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
_REPEAT_NS = 2_000_000_000


def now_ns() -> int:
    """Tell the time by the clock that times the presses.

    Returns:
        The time in nanoseconds. It never goes back.
    """
    return time.monotonic_ns()


class KeyPresses:
    """The keys held down on the keyboard, and the press that came last.

    Attributes:
        is_repeat: Whether the event told last is a press of a key held already.
        is_playback: Whether the event is of a macro played back. The engine sets
            it before it tells of the event.
        event_ns: When the event came that is told next, if it had to wait; None for
            one that comes now. It is set before the event is told.
        pressed_by_playback: Whether the last press, a repeat or not, was of a macro
            played back.
        pressed_at_ns: When the last press that was no repeat came.
        held_ns: How long the key released last had been held, in nanoseconds
            since the first press of it, not since a repeat.
        ime: The IME of the window that had the focus at the last press that was no
            repeat; None when no window had it.
    """

    def __init__(self) -> None:
        """Start with no key held."""
        self.is_repeat = False
        self.is_playback = False
        self.event_ns: int | None = None
        self.pressed_by_playback = False
        self.pressed_at_ns = 0
        self.held_ns = 0
        self.ime: ImeProvider | None = None
        self._first_pressed_at: dict[int, int] = {}
        self._last_pressed_at: dict[int, int] = {}

    def down(self, code: int) -> None:
        """Note a press.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        self.pressed_by_playback = self.is_playback
        now = self._event_time()
        before = self._last_pressed_at.get(code)
        self.is_repeat = before is not None and now - before <= _REPEAT_NS
        if not self.is_repeat:
            self._first_pressed_at[code] = self.pressed_at_ns = now
        self._last_pressed_at[code] = now

    def up(self, code: int) -> None:
        """Note a release.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        now = self._event_time()
        self.is_repeat = False
        self.held_ns = now - self._first_pressed_at.pop(code, now)
        self._last_pressed_at.pop(code, None)

    def still_down(self, code: int, at_ns: int) -> None:
        """Note a repeat that is not told as an event.

        Without it, the next repeat could come so late that it counts as a new press.

        Args:
            code: The virtual key code of the key on the keyboard.
            at_ns: When the repeat came.
        """
        if code in self._last_pressed_at:
            self._last_pressed_at[code] = at_ns

    def is_down(self, code: int) -> bool:
        """Say whether a key is known to be held.

        Args:
            code: The virtual key code of the key on the keyboard.

        Returns:
            False also when its release can have been missed.
        """
        return code in self._last_pressed_at

    def expect_new_press(self, code: int) -> None:
        """Take the next press for a new one, however soon it comes.

        For a key whose release can have been missed. If it was not, the release still
        tells how long the key was held.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        self._last_pressed_at.pop(code, None)

    def _event_time(self) -> int:
        """Tell when the event came.

        Returns:
            The time in nanoseconds.
        """
        return now_ns() if self.event_ns is None else self.event_ns
