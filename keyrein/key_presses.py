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


class KeyPresses:
    """The keys held down on the keyboard, and the press that came last.

    Attributes:
        is_repeat: Whether the event told last is a press of a key held already.
        is_playback: Whether the event is of a macro played back. The engine sets
            it before it tells of the event.
        pressed_by_playback: The keys whose last press that was no repeat was of a
            macro played back. `YamlConfig.on_press` keeps it, by the virtual key
            codes after a replacement: a macro presses the key that took the place.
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
        self.pressed_by_playback: set[int] = set()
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
        now = time.monotonic_ns()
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
        now = time.monotonic_ns()
        self.is_repeat = False
        self.held_ns = now - self._first_pressed_at.pop(code, now)
        self._last_pressed_at.pop(code, None)
