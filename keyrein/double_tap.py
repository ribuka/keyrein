"""Tells a key that is tapped twice from one that is tapped once.

It works as Tap Dance does in QMK and ZMK: the second press decides at once, and
the first one waits for it, until the time is over or another key is pressed.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from desktop_io.key import KeyTable
from desktop_io.uitree import Unresponsive, one_timeout_per_key_event
from keyhac.core import log
from keyhac.core.action import ToggleRecordingKeys
from keyrein.key_expressions import add_modifiers
from keyrein.toggle_ime import ToggleIme

if TYPE_CHECKING:
    from desktop_io.platform.base import ImeProvider
    from keyhac.core.keymap import Keymap

logger = log.getLogger("DoubleTap")


class TapKey:
    """What a key table holds for a key with a ``double_tap``.

    The engine asks it for `pressed` when the key is pressed. Called itself, as the
    list of key bindings does, it does the action of two taps.

    Attributes:
        code: The virtual key code of the key.
        tap: What one tap does, as a value of a key table; None for nothing.
        double_tap: What two taps do.
        term_ms: How long the second press can come after the first.
    """

    def __init__(
        self,
        keymap: "Keymap",
        code: int,
        tap: object | None,
        double_tap: object,
        term_ms: int,
    ) -> None:
        """Keep the actions.

        Args:
            keymap: The engine.
            code: The virtual key code of the key.
            tap: What one tap does; None for nothing.
            double_tap: What two taps do.
            term_ms: How long the second press can come after the first.
        """
        self._keymap = keymap
        self.code = code
        self.tap = tap
        self.double_tap = double_tap
        self.term_ms = term_ms

    def __repr__(self) -> str:
        """Describe it for the log and the list of key bindings.

        Returns:
            What each number of taps does.
        """
        tap = "" if self.tap is None else f"tap={self.tap!r}, "
        return f"DoubleTap({tap}double_tap={self.double_tap!r})"

    def __call__(self) -> None:
        """Do the action of two taps, for the window that has the focus."""
        ime = self._keymap.key_presses.ime
        _run(self._keymap, self.double_tap, _Press(self, 0, 0, ime))

    def pressed(self, held: int = 0) -> Callable[[], None]:
        """Make the action for a press of the key.

        Args:
            held: The bits of the modifiers to pass on to a key that is sent.

        Returns:
            The action, for the engine to call.
        """
        return partial(self._keymap.tap_wait.press, self, held)


@dataclass(frozen=True, eq=False)
class _Press:
    """What was so when a key was pressed.

    Attributes:
        key: What the key is assigned.
        held: The bits of the modifiers to pass on to a key that is sent.
        at_ns: The time.
        ime: The IME of the window that had the focus.
    """

    key: TapKey
    held: int
    at_ns: int
    ime: "ImeProvider | None"


class TapWait:
    """The wait for a second press. There is one at a time in an engine.

    All but `press`, which the engine calls while it handles a key, can be called
    at any time on the main thread.
    """

    def __init__(self, keymap: "Keymap") -> None:
        """Start without waiting.

        Args:
            keymap: The engine.
        """
        self._keymap = keymap
        self._first: _Press | None = None
        self._timer: threading.Timer | None = None
        #: What the repeats of the key pressed last do again.
        self._decided: tuple[TapKey, object] | None = None
        self._resent: set[int] = set()

    def is_for(self, code: int) -> bool:
        """Say whether a second press of a key is awaited.

        Args:
            code: The virtual key code of the key.

        Returns:
            Whether it is that key.
        """
        return self._first is not None and self._first.key.code == code

    def resends(self, code: int) -> bool:
        """Say whether keyrein is to send a key itself, for want of an assignment.

        A key sent for the tap goes behind those Windows has already, so a key
        pressed after it goes there too, and so does its release.

        Args:
            code: The virtual key code of the key.

        Returns:
            Whether the press of it ended a wait.
        """
        return code in self._resent

    def before_press(self, code: int, find: Callable[[], object | None]) -> None:
        """Do the tap that waits, unless this press can be the second one.

        Called before the assignment is looked up, as the tap can change it.

        Args:
            code: The virtual key code of the key, which is no repeat.
            find: Gives what the key is assigned now.
        """
        self._decided = None
        self._resent.discard(code)
        first = self._first
        if first is None:
            return
        waited_ns = self._keymap.key_presses.pressed_at_ns - first.at_ns
        in_time = waited_ns <= first.key.term_ms * 1_000_000
        if self.is_for(code) and in_time and find() is first.key:
            return
        self._stop()
        if first.key.tap is not None:
            self._resent.add(code)
            _run(self._keymap, first.key.tap, first, taps=1)

    def press(self, key: TapKey, held: int) -> None:
        """Count a press, or do the action again for a repeat.

        Args:
            key: What the key is assigned.
            held: The bits of the modifiers to pass on to a key that is sent.
        """
        presses = self._keymap.key_presses
        press = _Press(key, held, presses.pressed_at_ns, presses.ime)
        if presses.is_repeat:
            if self._decided is not None and self._decided[0] is key:
                _run(self._keymap, self._decided[1], press)
        elif self._first is not None and self._first.key is key:
            self._decide(press, key.double_tap, taps=2)
        else:
            self._wait(press)

    def cancel(self) -> None:
        """Stop waiting, and do no tap."""
        self._stop()
        self._decided = None

    def _wait(self, press: _Press) -> None:
        """Wait for the second press.

        Args:
            press: The first one.
        """
        self._stop()
        if press.key.tap is None:
            # Else the application would get the release alone.
            self._keymap.blocked_keys.add(press.key.code)
        timer = threading.Timer(
            press.key.term_ms / 1000,
            lambda: self._keymap.call_on_main_thread(lambda: self._time_up(press)),
        )
        timer.daemon = True
        timer.start()
        self._first, self._timer = press, timer

    def _stop(self) -> None:
        """Stop waiting."""
        if self._timer is not None:
            self._timer.cancel()
        self._first = self._timer = None

    def _time_up(self, first: _Press) -> None:
        """Do the tap when no second press came.

        Args:
            first: The press the time was for. Another one can be waiting by now.
        """
        keymap = self._keymap
        with keymap._lock, one_timeout_per_key_event():
            stands_aside = keymap._stands_aside
            if not keymap._hook.installed or (stands_aside and stands_aside()):
                self.cancel()
            if self._first is first:
                self._decide(first, first.key.tap, taps=1)

    def _decide(self, press: _Press, action: object | None, taps: int) -> None:
        """End the wait with an action.

        Args:
            press: The press it is for.
            action: The action; None for nothing.
            taps: How many presses led to it.
        """
        self._stop()
        if action is None:
            return
        if not isinstance(action, ToggleIme):  # once per press
            self._decided = press.key, action
        _run(self._keymap, action, press, taps)


def _run(keymap: "Keymap", action: object, press: _Press, taps: int = 0) -> None:
    """Do an action as the engine does it, for a press that can be over by now.

    Args:
        keymap: The engine.
        action: The value of a key table.
        press: The press it is for.
        taps: How many presses led to it; 0 when they were counted before.
    """
    try:
        if isinstance(action, str):
            with keymap.get_input_context() as context:
                context.send_key(add_modifiers(action, press.held))
        elif isinstance(action, KeyTable):
            keymap._enter_multi_stroke(action)
        elif isinstance(action, ToggleIme):
            action.toggle(press.ime)
        elif callable(action):
            if isinstance(action, ToggleRecordingKeys):
                _leave_out_of_macro(keymap, press.key.code, taps)
            action()
    except Unresponsive as error:
        logger.warning(f"{action!r} stopped: {error}")
    except Exception:
        # The key that ended the wait still has to do its own.
        logger.exception(f"{action!r} failed.")


def _leave_out_of_macro(keymap: "Keymap", code: int, taps: int) -> None:
    """Take the presses that end a recording out of it.

    Played back, they would start another recording, or do what one tap does. Their
    releases are left out with them, by the engine.

    Args:
        keymap: The engine.
        code: The virtual key code of the key.
        taps: How many presses to take out.
    """
    recorded = keymap.replay_buffer.seq
    if not keymap.replay_buffer.recording:
        return
    presses = [
        index
        for index, (other, down) in enumerate(recorded)
        if down and keymap._vk_vk_map.get(other, other) == code
    ]
    for index in reversed(presses[len(presses) - taps :]):
        del recorded[index]
