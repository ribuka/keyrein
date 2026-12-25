"""Keeps what is known of each press of a key, whatever the key is assigned to.

Windows repeats the press of a key for as long as it is held, and nothing in the
event says that it is a repeat. The assignment can be another one by then: of
other modifiers, another window, or a file loaded anew.
"""

import contextlib
import time
from collections.abc import Generator
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from desktop_io.platform.base import ImeProvider, KeyEvent

#: Windows waits up to a second before the first repeat. A press that comes longer
#: after the one before is a new one: the release was missed, as happens on the
#: screen of Ctrl + Alt + Delete.
_REPEAT_NS = 2_000_000_000

#: How much later than it was an event can seem, or earlier: the clock that Windows
#: gives the time of an event by moves on every 15.6 ms.
_TICK_MS = 16

_NS_PER_MS = 1_000_000


def now_ns() -> int:
    """Tell the time by which the presses of keys are measured.

    Returns:
        The time in nanoseconds.
    """
    return time.monotonic_ns()


def is_repeat_after(before_ns: int | None, at_ns: int) -> bool:
    """Say whether a press of a key that was not released is a repeat.

    Args:
        before_ns: When the press before it came, a repeat or not; None for none.
        at_ns: When it came.

    Returns:
        Whether it is one, and not a new press after a release that was missed.
    """
    return before_ns is not None and at_ns - before_ns <= _REPEAT_NS


class KeyPresses:
    """The keys held down on the keyboard, and the press that came last.

    Attributes:
        is_repeat: Whether the event told last is a press of a key held already.
        is_playback: Whether the event is of a macro played back.
        is_late: Whether the event told last came late for certain.
        pressed_by_playback: Whether the last press, a repeat or not, was of a macro
            played back.
        pressed_at_ns: When the last press that was no repeat came.
        held_ns: How long the key released last had been held, in nanoseconds
            since the first press of it, not since a repeat.
        ime: The IME of the window that had the focus at the last press that was no
            repeat; None when no window had it.
        at_ns: When the event that is handled happened, the latest that it can be;
            None for now.
    """

    def __init__(self) -> None:
        """Start with no key held."""
        self.is_repeat = False
        self.is_playback = False
        self.is_late = False
        self.pressed_by_playback = False
        self.pressed_at_ns = 0
        self.held_ns = 0
        self.ime: ImeProvider | None = None
        self.at_ns: int | None = None
        self._earliest_ns = 0
        self._first_pressed_at: dict[int, int] = {}
        self._last_pressed_at: dict[int, int] = {}

    @contextlib.contextmanager
    def telling(self, event: "KeyEvent") -> Generator[None]:
        """Have what is told within be of an event, at the time it happened.

        Args:
            event: The event.

        Yields:
            Nothing.
        """
        self.is_playback = event.kind == "replay"
        self.is_late = event.late_ms > _TICK_MS
        now = now_ns()
        self._earliest_ns = now - (event.late_ms + _TICK_MS) * _NS_PER_MS
        latest_ns = now - max(0, event.late_ms - _TICK_MS) * _NS_PER_MS
        before, self.at_ns = self.at_ns, latest_ns
        try:
            yield
        finally:
            self.at_ns = before

    def down(self, code: int) -> None:
        """Note a press.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        self.pressed_by_playback = self.is_playback
        now = self.event_time()
        self.is_repeat = is_repeat_after(self._last_pressed_at.get(code), now)
        if not self.is_repeat:
            self._first_pressed_at[code] = self.pressed_at_ns = now
        self._last_pressed_at[code] = now

    def up(self, code: int) -> None:
        """Note a release.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        now = self.event_time()
        self.is_repeat = False
        self.held_ns = now - self._first_pressed_at.pop(code, now)
        self._last_pressed_at.pop(code, None)

    def still_held(self, code: int, at_ns: int) -> None:
        """Note a repeat that nothing else is told of.

        Args:
            code: The virtual key code of the key on the keyboard. It does not matter
                when its press was not told.
            at_ns: When it came.
        """
        if code in self._last_pressed_at:
            self._last_pressed_at[code] = at_ns

    def forget(self, code: int) -> None:
        """Have the next press of a key be a new one, however soon it comes.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        self._first_pressed_at.pop(code, None)
        self._last_pressed_at.pop(code, None)

    def event_time(self) -> int:
        """Tell when the event that is handled happened, the latest that it can be.

        Returns:
            The time in nanoseconds.
        """
        return now_ns() if self.at_ns is None else self.at_ns

    def can_be_by(self, at_ns: int) -> bool:
        """Say whether the event told last can have happened by some time.

        Args:
            at_ns: The time in nanoseconds.

        Returns:
            Whether it can.
        """
        return self._earliest_ns <= at_ns
