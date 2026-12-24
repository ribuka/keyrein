"""Tells a key that is tapped twice from one that is tapped once.

It works as Tap Dance does in QMK and ZMK: the second press decides at once, and
the first one waits for it, until the time is over or another key is pressed.
"""

import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from desktop_io.key import KeyCondition, KeyTable
from desktop_io.uitree import Unresponsive, one_timeout_per_key_event
from keyhac.core import log
from keyhac.core.action import ToggleRecordingKeys
from keyrein.key_expressions import add_modifiers
from keyrein.toggle_ime import ToggleIme

if TYPE_CHECKING:
    from desktop_io.platform.base import ImeProvider
    from keyhac.core.keymap import Keymap

logger = log.getLogger("DoubleTap")

#: How long the keys Windows had already can take to come through the hook. It takes
#: a hook out that needs about this long for one key.
_CATCH_UP_NS = 300_000_000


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
        recorded: The macro it is recorded in, and where; None when it is in none.
    """

    key: TapKey
    held: int
    at_ns: int
    ime: "ImeProvider | None"
    recorded: tuple[list[tuple[int, bool]], int] | None = None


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
        #: By key code: the action the last press of the key led to, for its repeats.
        self._decided: dict[int, tuple[_Press, object]] = {}
        #: When keys were sent last that the next one must not overtake.
        self._sent_at_ns = -_CATCH_UP_NS
        self._resends = False
        self._resent: set[int] = set()
        self._recorded = 0

    def is_for(self, code: int) -> bool:
        """Say whether a second press of a key is awaited.

        Args:
            code: The virtual key code of the key.

        Returns:
            Whether it is that key.
        """
        return self._first is not None and self._first.key.code == code

    def resends_press(self, code: int) -> bool:
        """Say whether keyrein is to send a key itself, for want of an assignment.

        A key sent for the tap goes behind those Windows has already. So these have
        to go there too: the key that ended the wait, and those soon after it.

        Args:
            code: The virtual key code of the key, of which a press is handled.

        Returns:
            Whether to send it.
        """
        if self._resends:
            self._resent.add(code)
        return self._is_resent(code)

    def resends_release(self, code: int) -> bool:
        """Say whether keyrein is to send the release of a key, as it did the press.

        Args:
            code: The virtual key code of the key.

        Returns:
            Whether to send it.
        """
        is_resent = self._is_resent(code)
        self._resent.discard(code)
        return is_resent

    def _is_resent(self, code: int) -> bool:
        """Look up a key that is sent now if it is to be sent.

        Args:
            code: The virtual key code of the key.

        Returns:
            Whether keyrein sends its events.
        """
        if code not in self._resent:
            return False
        self._sent_at_ns = time.monotonic_ns()
        return True

    def repeat_of(self, key: KeyCondition) -> Callable[[], None] | None:
        """Give what a key held down does again, whatever it is assigned by now.

        Args:
            key: The key event.

        Returns:
            The action, or None when the event is no repeat of a key with one.
        """
        is_repeat = self._keymap.key_presses.is_repeat and not key.oneshot
        if not is_repeat or key.vk not in self._decided:
            return None
        press, action = self._decided[key.vk]
        return partial(_run, self._keymap, action, press)

    def before_press(self, code: int, find: Callable[[], object | None]) -> None:
        """Do the tap that waits, unless this press can be the second one.

        Called before the assignment is looked up, as the tap can change it.

        Args:
            code: The virtual key code of the key, which is no repeat.
            find: Gives what the key is assigned now.
        """
        first = self._first
        if first is not None and not self._can_be_second(first, code, find):
            self._decide(first.key.tap, first)
        self._decided.pop(code, None)
        self._resent.discard(code)
        since_ns = self._keymap.key_presses.pressed_at_ns - self._sent_at_ns
        self._resends = since_ns < _CATCH_UP_NS
        self._recorded = len(self._keymap.replay_buffer.seq)

    def _can_be_second(
        self, first: _Press, code: int, find: Callable[[], object | None]
    ) -> bool:
        """Say whether the press that is handled is the second of two taps.

        Args:
            first: The first one.
            code: The virtual key code of the key.
            find: Gives what the key is assigned now.

        Returns:
            Whether it is the same key, in time, with the same assignment.
        """
        waited_ns = self._keymap.key_presses.pressed_at_ns - first.at_ns
        in_time = waited_ns <= first.key.term_ms * 1_000_000
        return self.is_for(code) and in_time and find() is first.key

    def press(self, key: TapKey, held: int) -> None:
        """Count a press.

        A repeat is none. It gets here when the key had another assignment as it was
        pressed, or when the wait was canceled.

        Args:
            key: What the key is assigned.
            held: The bits of the modifiers to pass on to a key that is sent.
        """
        presses = self._keymap.key_presses
        if presses.is_repeat:
            return
        macro = self._keymap.replay_buffer.seq
        recorded = (macro, self._recorded) if len(macro) > self._recorded else None
        press = _Press(key, held, presses.pressed_at_ns, presses.ime, recorded)
        if self._first is not None and self._first.key is key:
            self._decide(key.double_tap, self._first, press)
        else:
            self._wait(press)

    def cancel(self) -> None:
        """Stop waiting, do no tap, and forget the keys held down."""
        self._stop()
        self._decided.clear()
        self._resent.clear()
        self._resends = False
        self._sent_at_ns = -_CATCH_UP_NS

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
                self._decide(first.key.tap, first)

    def _decide(self, action: object | None, *presses: _Press) -> None:
        """End the wait with an action.

        Args:
            action: The action; None for nothing.
            *presses: The presses that led to it. It is for the last one.
        """
        self._stop()
        if action is None:
            return
        press = presses[-1]
        self._sent_at_ns = time.monotonic_ns()
        if isinstance(action, (ToggleIme, KeyTable)):
            # Once per press: the repeats do nothing, whatever the key is by then.
            self._keymap.blocked_keys.add(press.key.code)
        else:
            self._decided[press.key.code] = press, action
        if isinstance(action, ToggleRecordingKeys):
            _leave_out_of_macro(self._keymap, presses)
        _run(self._keymap, action, press)


def _run(keymap: "Keymap", action: object, press: _Press) -> None:
    """Do an action as the engine does it, for a press that can be over by now.

    Args:
        keymap: The engine.
        action: The value of a key table.
        press: The press it is for.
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
            action()
    except Unresponsive as error:
        logger.warning(f"{action!r} stopped: {error}")
    except Exception:
        # The key that ended the wait still has to do its own.
        logger.exception(f"{action!r} failed.")


def _leave_out_of_macro(keymap: "Keymap", presses: Sequence[_Press]) -> None:
    """Take the presses that end a recording out of it.

    Played back, they would start another recording, or do what one tap does. Their
    releases are left out with them, by the engine.

    Args:
        keymap: The engine.
        presses: The presses, in order.
    """
    buffer = keymap.replay_buffer
    for press in reversed(presses):
        if not buffer.recording or press.recorded is None:
            continue
        macro, index = press.recorded
        if macro is buffer.seq:  # else another recording was started since
            del macro[index]
