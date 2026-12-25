"""Decides whether a key that holds a layer was tapped or held.

It works as ``balanced`` does in ZMK and Permissive Hold in QMK: the release that comes
first decides, or the time. The keys pressed meanwhile are kept back, and handled in
their order after that, each at the time it was really pressed or released.
"""

from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING

from desktop_io.key import KeyCondition
from desktop_io.uitree import one_timeout_per_key_event
from keyhac.core import log
from keyrein.engine_timer import EngineTimer
from keyrein.key_presses import is_repeat_after, now_ns
from keyrein.late_action import do_late
from keyrein.timed_tap import untimed
from keyrein.yaml_config import WaitedTap, YamlConfig

if TYPE_CHECKING:
    from desktop_io.platform.base import ImeProvider, KeyEvent
    from keyhac.core.keymap import Keymap

logger = log.getLogger("HoldWait")

_NS_PER_MS = 1_000_000


@dataclass(eq=False)
class _Key:
    """What is known of a key that is held down, from its press to its release.

    Attributes:
        pressed_at_ns: When its last press came, a repeat or not; None when events were
            missed since, so that the next press is no repeat of it.
        is_resent: Whether keyrein sent the press, for want of an assignment. Then it
            sends the repeats and the release too: Windows could pass them on first.
        is_dropped: Whether the press was thrown away. Then its repeats are as well.
        is_spent: Whether the release does no tap: the press was thrown away, or was
            decided to hold a layer, or its wait was given up.
        is_open: Whether events were missed while it was spent. What was done to the key
            meanwhile cannot be told, so the event that comes first decides: a press is
            a new one, and a release is that of the old press.
    """

    pressed_at_ns: int | None
    is_resent: bool = False
    is_dropped: bool = False
    is_spent: bool = False
    is_open: bool = False

    @property
    def may_hold_layer(self) -> bool:
        """Whether a layer can be left on when its release does not come."""
        return self.is_spent and not self.is_dropped and not self.is_open


@dataclass(eq=False)
class _Event:
    """A key event that is kept back.

    Attributes:
        code: The virtual key code of the key on the keyboard.
        down: Whether it is a press. It is never a repeat.
        at_ns: When it came.
        is_playback: Whether a macro played it back.
        is_stale: Whether it is the release of a press from before events were missed.
        is_assumed: Whether it stands for a release that did not come.
        is_hold: Whether a press is to hold its layer, as the mouse was used since.
    """

    code: int
    down: bool
    at_ns: int
    is_playback: bool
    is_stale: bool = False
    is_assumed: bool = False
    is_hold: bool = False


@dataclass(frozen=True, eq=False)
class _Press:
    """The press that is to be decided.

    Attributes:
        code: The virtual key code of the key on the keyboard.
        modifier: The bit of the layer it can hold.
        at_ns: When it came.
        is_playback: Whether a macro played it back. It has no time then.
        tap: What it does as a tap.
        ime: The IME of the window that had the focus.
    """

    code: int
    modifier: int
    at_ns: int
    is_playback: bool
    tap: WaitedTap
    ime: "ImeProvider | None"

    def is_over_at(self, at_ns: int) -> bool:
        """Say whether it was held for too long to be a tap by some time."""
        return not self.is_playback and at_ns > self.ends_at_ns

    def remaining_ms(self) -> int:
        """Tell how long to wait until it is held for too long, above 0."""
        remaining_ns = self.ends_at_ns - now_ns()
        return max(0, remaining_ns // _NS_PER_MS) + 1

    @property
    def ends_at_ns(self) -> int:
        """The last moment at which its release makes it a tap."""
        return self.at_ns + self.tap.term_ms * _NS_PER_MS


class HoldWait:
    """The keys held down, the press to be decided, and what is kept back meanwhile.

    There is one in an engine. Its methods are to be called on the main thread.
    """

    def __init__(self, keymap: "Keymap") -> None:
        """Start with no key held.

        Args:
            keymap: The engine.
        """
        self._keymap = keymap
        self._keys: dict[int, _Key] = {}
        self._press: _Press | None = None
        self._kept: deque[_Event] = deque()
        self._timer = EngineTimer(keymap, self.events_missed)
        #: Up to when all events are known. Those after it can be on their way, as the
        #: thread was busy: Windows tells of them before a timer that is due.
        self._known_ns = 0
        self._is_handling_kept = False

    @property
    def is_waiting(self) -> bool:
        """Whether a press is still to be decided."""
        return self._press is not None

    # -- the events ----------------------------------------------------------

    def takes(self, event: "KeyEvent") -> bool | None:
        """Look at a key event before the engine does.

        Args:
            event: The event, which `KeyPresses.telling` was told of.

        Returns:
            Whether to keep it from the application, or None when the engine is to
            handle it as any other.
        """
        self._known_ns = self._time_of_event()
        if event.kind != "replay" and not self._is_handling_kept:
            # A macro has no times, and the user goes on with other keys.
            while self._press is not None and self._press.is_playback:
                self._decide_hold()
                self._go_on()
        is_kept_back = self._press is not None or self._is_handling_kept
        if event.down:
            return self._takes_press(event, is_kept_back=is_kept_back)
        return self._takes_release(event, is_kept_back=is_kept_back)

    def _time_of_event(self) -> int:
        """Tell when the event that is handled happened.

        That is not exact when the thread was busy. If it can have happened within the
        time of the press to be decided, it did: what the user typed is not to be lost.
        """
        presses, press = self._keymap.key_presses, self._press
        at_ns = presses.event_time()
        if press is None or not (self._timer.is_due or presses.is_late):
            return at_ns
        if not presses.can_be_by(press.ends_at_ns):
            return at_ns
        return min(at_ns, press.ends_at_ns)

    def _takes_press(self, event: "KeyEvent", *, is_kept_back: bool) -> bool | None:
        """Look at a press. See `takes`."""
        code, now = event.vk, self._known_ns
        key = self._keys.get(code)
        if key is not None and is_repeat_after(key.pressed_at_ns, now):
            key.pressed_at_ns = now
            if is_kept_back or key.is_dropped:
                self._keymap.key_presses.still_held(code, now)
                return True
            return self._resend(event) if key.is_resent else None
        self._keys[code] = _Key(now)
        if is_kept_back:
            if key is not None and key.pressed_at_ns is not None:
                self._keep(event, now, is_assumed=True)
            self._keep(event, now)
            self._go_on()
            return True
        if key is not None and key.may_hold_layer:
            self._end_layer(code)
        if key is not None and key.is_open:
            self._keymap.key_presses.forget(code)
        return None

    def _takes_release(self, event: "KeyEvent", *, is_kept_back: bool) -> bool | None:
        """Look at a release. See `takes`."""
        code = event.vk
        key = self._keys.pop(code, None)
        is_stale = key is not None and key.is_open
        if is_kept_back:
            self._keep(event, self._known_ns, is_stale=is_stale)
            self._go_on()
            return True
        if key is None:
            return None
        if is_stale:
            self._release_stale(code)
            return False
        if key.is_spent:
            self._keymap._last_keydown = None
        return self._resend(event) if key.is_resent else None

    def _keep(
        self,
        event: "KeyEvent",
        at_ns: int,
        *,
        is_stale: bool = False,
        is_assumed: bool = False,
    ) -> None:
        """Keep an event back.

        Args:
            event: The event, or the press before which a release is assumed.
            at_ns: When it came.
            is_stale: See `_Event`.
            is_assumed: See `_Event`.
        """
        down = event.down and not is_assumed
        is_playback = event.kind == "replay"
        self._kept.append(
            _Event(event.vk, down, at_ns, is_playback, is_stale, is_assumed)
        )

    def _resend(self, event: "KeyEvent") -> bool:
        """Have the engine handle an event of a key that keyrein sent itself.

        Args:
            event: A repeat or a release.

        Returns:
            True, as the application gets it from keyrein.
        """
        if not self._engine_takes(event.vk, down=event.down):
            self._send(event.vk, down=event.down)
        return True

    def mouse_used(self) -> None:
        """Decide for the layer, as a click or a turn of the wheel does not wait.

        The keys of the queue that are still held are for the layer as well.
        """
        if self._press is None:
            return
        keymap = self._keymap
        if keymap._stands_aside is not None and keymap._stands_aside():
            return  # which has given up the wait
        if keymap.remote_desktop.is_in_front():
            self.cancel()
            return
        released = set()
        for event in reversed(self._kept):
            if event.down:
                event.is_hold = event.code not in released
            else:
                released.add(event.code)
        with one_timeout_per_key_event():
            self._decide_hold()
            self._go_on()

    # -- the decision --------------------------------------------------------

    def starts(self, code: int) -> bool:
        """Begin to wait, when the press that is handled is to be decided.

        Args:
            code: The virtual key code of the key on the keyboard. Everything that a
                press does before its assignment is looked up was done.

        Returns:
            Whether the engine is to do no more with it.
        """
        keymap = self._keymap
        presses = keymap.key_presses
        if presses.is_repeat or not isinstance(keymap.config, YamlConfig):
            return False
        replaced = keymap._vk_vk_map.get(code, code)
        tap = keymap.config.waited_tap(keymap, replaced)
        if tap is None:
            return False
        keymap._set_last_key_text(KeyCondition(replaced, keymap._modifier))
        # No tap of a modifier that was pressed before.
        keymap._last_keydown = None
        self._press = _Press(
            code=code,
            modifier=keymap._vk_mod_map[replaced],
            at_ns=presses.pressed_at_ns,
            is_playback=presses.is_playback,
            tap=tap,
            ime=presses.ime,
        )
        self._start_timer()
        return True

    def _start_timer(self) -> None:
        """Wait for the time to be over, unless there is none or it was decided."""
        press = self._press
        if press is None or press.is_playback or self._is_handling_kept:
            return
        if self._timer.is_due:
            return  # The main thread gets to it after the events that are on their way.
        self._timer.start(press.remaining_ms(), self._time_up)

    def _time_up(self) -> None:
        """Decide for the layer, or wait on when the timer was early."""
        if self._keymap.remote_desktop.is_in_front():
            self.cancel()
        else:
            self._known_ns = now_ns()
            self._go_on()

    def _go_on(self) -> None:
        """Decide what can be decided, and handle what was kept back until then."""
        if self._is_handling_kept:
            return  # a key of a macro, which one that was kept back plays
        self._is_handling_kept = True
        try:
            while self._press is not None or self._kept:
                if self._press is None:
                    self._handle(self._kept.popleft())
                elif not self._decide(self._press):
                    break
        finally:
            self._is_handling_kept = False
        self._start_timer()

    def _decide(self, press: _Press) -> bool:
        """Decide the press by the first of the events kept back that can.

        Args:
            press: The press.

        Returns:
            Whether it is decided.
        """
        pressed_since: set[int] = set()
        for event in self._kept:
            is_own = event.code == press.code
            if press.is_over_at(event.at_ns) or (is_own and event.is_assumed):
                break
            if press.is_playback and not event.is_playback:
                break
            if event.down:
                pressed_since.add(event.code)
            elif is_own:
                self._decide_tap(event)
                return True
            elif event.code in pressed_since and not event.is_assumed:
                break
        else:
            if not press.is_over_at(self._known_ns):
                return False
        self._decide_hold()
        return True

    def _decide_hold(self) -> None:
        """Turn on the layer until the key is released."""
        press = self._end_wait()
        key = self._keys.get(press.code)
        if key is not None:
            key.is_spent = True
        self._keymap._modifier |= press.modifier

    def _decide_tap(self, release: _Event) -> None:
        """Release the key, and do its tap.

        Args:
            release: The release, which is among the events kept back.
        """
        press = self._end_wait()
        self._kept.remove(release)
        self._handle(release)
        action = untimed(press.tap.action)
        if not isinstance(action, str):
            self._keymap._cancel_oneshot_win_alt()
        do_late(self._keymap, action, press.tap.held, press.ime)

    def _end_wait(self) -> _Press:
        """Stop waiting, and have a macro that is recorded get the press.

        Returns:
            The press.
        """
        press = self._press
        assert press is not None
        self._stop()
        buffer = self._keymap.replay_buffer
        if buffer.recording:
            buffer.record(press.code, True)
        return press

    def _stop(self) -> None:
        """Wait for no decision any more."""
        self._timer.stop()
        self._press = None

    # -- after the decision --------------------------------------------------

    def _handle(self, event: _Event) -> None:
        """Handle an event that was kept back as if it came now, but at its time.

        Args:
            event: The event.
        """
        try:
            if event.is_stale:
                self._release_stale(event.code)
                self._send(event.code, down=False)
            elif event.down:
                self._handle_press(event)
            else:
                self._handle_release(event)
        except Exception:
            # The keys after it still have to do their own.
            logger.exception("A key that was kept back failed.")

    def _handle_press(self, event: _Event) -> None:
        """Handle a press that was kept back.

        Args:
            event: The press.
        """
        code = event.code
        key = self._keys.get(code)
        if key is not None:
            # What was so of an earlier press, when both were kept back.
            key.is_resent = key.is_spent = False
        self._keymap.key_presses.forget(code)
        is_taken = self._engine_takes(
            code, down=True, at_ns=event.at_ns, is_playback=event.is_playback
        )
        if key is not None and key.pressed_at_ns is not None:
            self._keymap.key_presses.still_held(code, key.pressed_at_ns)
        if not is_taken:
            if key is not None:
                key.is_resent = True
            self._send(code, down=True)
        if self._press is not None and event.is_hold:
            self._decide_hold()

    def _handle_release(self, event: _Event) -> None:
        """Handle a release that was kept back.

        Args:
            event: The release.
        """
        if event.is_assumed:
            self._keymap._last_keydown = None
        is_taken = self._engine_takes(
            event.code, down=False, at_ns=event.at_ns, is_playback=event.is_playback
        )
        if not is_taken:
            self._send(event.code, down=False)

    def _engine_takes(
        self,
        code: int,
        *,
        down: bool,
        at_ns: int | None = None,
        is_playback: bool | None = None,
    ) -> bool:
        """Have the engine handle an event.

        Args:
            code: The virtual key code of the key on the keyboard.
            down: Whether it is a press.
            at_ns: When it came; None for the time of the event that is handled.
            is_playback: Whether a macro played it back; None for that of the event
                that is handled.

        Returns:
            Whether it did something with it. Else the application is to get it, also
            when it failed.
        """
        keymap = self._keymap
        presses = keymap.key_presses
        before = presses.at_ns
        if at_ns is not None:
            presses.at_ns = at_ns
        if is_playback is not None:
            presses.is_playback = is_playback
        try:
            return bool(keymap._on_key_down(code) if down else keymap._on_key_up(code))
        except Exception:
            logger.exception("A key failed, and goes to the application.")
            return False
        finally:
            presses.at_ns = before

    def _send(self, code: int, *, down: bool) -> None:
        """Send a key to the application as it was pressed or released.

        Args:
            code: The virtual key code of the key on the keyboard.
            down: Whether it is a press.
        """
        with self._keymap.get_input_context() as context:
            context.send_key_by_vk(code, down=down)

    def _end_layer(self, code: int) -> None:
        """End a layer of which the release of the key did not come.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        self._keymap._last_keydown = None
        self._engine_takes(code, down=False)

    def _release_stale(self, code: int) -> None:
        """Follow a release of a press from before events were missed.

        It does nothing, and the application is to get it: it can have the press.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        keymap = self._keymap
        keymap.key_presses.up(code)
        keymap._last_keydown = None
        if keymap.replay_buffer.recording:
            keymap.replay_buffer.record(code, False)

    # -- giving up -----------------------------------------------------------

    def cancel(self) -> None:
        """Stop waiting, do neither, and throw away what was kept back.

        Only the releases of keys pressed before are done: the application would take
        those keys for held.
        """
        press, kept = self._press, self._kept
        self._stop()
        self._kept = deque()
        if press is not None and press.code in self._keys:
            self._keys[press.code].is_spent = True
        thrown_away: set[int] = set()
        for event in kept:
            if event.down:
                thrown_away.add(event.code)
            elif event.code in thrown_away:
                thrown_away.discard(event.code)
            else:
                self._keymap._last_keydown = None
                self._handle(event)
        for code in thrown_away & self._keys.keys():
            self._keys[code].is_spent = self._keys[code].is_dropped = True
        if not self._keymap._hook.installed:
            self._open_keys()

    def events_missed(self) -> None:
        """Give up the wait, as key events went past the engine or are about to."""
        self.cancel()
        self._open_keys()

    def _open_keys(self) -> None:
        """Have the next event of each key that is spent decide what it is."""
        for key in self._keys.values():
            key.pressed_at_ns = None
            key.is_open = key.is_spent

    def is_pressed_anew(self, code: int) -> bool:
        """Say whether a press of a key would be no repeat, however soon it comes.

        Args:
            code: The virtual key code of the key on the keyboard.

        Returns:
            Whether events were missed that can have been its release.
        """
        return code in self._keys and self._keys[code].is_open

    def forget(self, code: int) -> None:
        """Forget a key, as the engine is not told of its new press.

        Args:
            code: The virtual key code of the key on the keyboard.
        """
        key = self._keys.pop(code, None)
        if key is not None and key.may_hold_layer:
            self._end_layer(code)
        if key is not None and key.is_open:
            self._keymap.key_presses.forget(code)
