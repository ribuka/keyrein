"""Waits until it is clear whether a key that can hold a layer is tapped or held.

It works as ``balanced`` does in ZMK and Permissive Hold in QMK: the key is tapped
when it is released in time, and held when another key is pressed and released before
that. What comes meanwhile is kept back, and handled in the same order after it.
"""

from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING

from keyhac.core import log
from keyrein.engine_timer import EngineTimer
from keyrein.key_presses import KeyPresses, now_ns
from keyrein.yaml_config import YamlConfig

if TYPE_CHECKING:
    from desktop_io.platform.base import KeyEvent
    from keyhac.core.keymap import Keymap

logger = log.getLogger("HoldWait")

_NS_PER_MS = 1_000_000


@dataclass
class _Event:
    """What came while a key waited.

    Attributes:
        code: The virtual key code of the key on the keyboard; None for the mouse.
        is_down: Whether the key was pressed.
        is_playback: Whether it is of a macro played back.
        at_ns: When it came.
        repeated_ns: When the last repeat of the press came; None without one.
    """

    code: int | None
    is_down: bool
    is_playback: bool
    at_ns: int
    repeated_ns: int | None = None


@dataclass
class _Waiting:
    """The key that waits.

    Attributes:
        code: The virtual key code of the key on the keyboard.
        layer: The bit of the modifier that stands for its layer.
        at_ns: When it was pressed.
        term_ms: How long it can be held and still count as tapped; None for a key of
            a macro, which does not keep the time.
        has_timer: Whether the end of that time is awaited.
    """

    code: int
    layer: int
    at_ns: int
    term_ms: int | None
    has_timer: bool = False

    def is_over(self, at_ns: int) -> bool:
        """Say whether it was held too long to count as tapped.

        Args:
            at_ns: Until when.

        Returns:
            Whether the time was over by then.
        """
        if self.term_ms is None:
            return False
        return at_ns - self.at_ns > self.term_ms * _NS_PER_MS


class HoldWait:
    """Hands the key events to the engine, some of them later than they came.

    One key waits at a time. The engine has handled its press, but for its layer.
    Everything is called on the main thread, with the engine locked.
    """

    def __init__(self, keymap: "Keymap") -> None:
        """Start without a key that waits.

        Args:
            keymap: The engine.
        """
        self._keymap = keymap
        self._waiting: _Waiting | None = None
        #: What came after the key that waits, or is still to be handled.
        self._events: deque[_Event] = deque()
        self._is_catching_up = False
        self._timer = EngineTimer(keymap, self.on_keys_missed)
        # Not the engine's: that one hears of the keys later.
        self._arrivals = KeyPresses()
        #: The keys whose press was sent by keyrein, and that were not released since.
        self._resent: set[int] = set()
        #: The keys whose press was given up, and that were not released since.
        self._given_up: set[int] = set()
        #: The keys that waited and are not to be tapped by their next release.
        self._not_tapped: set[int] = set()

    @property
    def is_waiting(self) -> bool:
        """Whether a key waits."""
        return self._waiting is not None

    def handle(self, event: "KeyEvent") -> bool:
        """Have the engine handle a key event, now or later.

        Args:
            event: The event.

        Returns:
            Whether to keep it from the application.
        """
        code, now = event.vk, now_ns()
        is_playback = event.kind == "replay"
        is_repeat = self._note_arrival(event)
        if code in self._given_up:
            if not is_repeat:
                self._given_up.discard(code)
            if is_repeat or not event.down:
                return True
        if not is_playback:
            self._end_macro()
        if not self._is_behind():
            is_taken = self._tell(code, is_down=event.down, is_playback=is_playback)
            self._catch_up()  # with the key itself, when it is one that waits
            return is_taken
        if is_repeat:
            self._note_repeat(code, now)
        else:
            self._events.append(_Event(code, event.down, is_playback, now))
            self._catch_up()
        return True

    def on_mouse(self) -> None:
        """Take a click or a turn of the wheel: the keys held for it are not tapped."""
        if not self._is_behind():
            return
        keymap = self._keymap
        # As for a key, which gets here only after these questions.
        if keymap._stands_aside is not None and keymap._stands_aside():
            self.on_keys_missed()
        elif keymap.remote_desktop.is_in_front():
            self.stop()
        else:
            self._events.append(_Event(None, False, False, now_ns()))
            self._catch_up()

    def on_keys_missed(self) -> None:
        """Stop waiting, as keys can be released without the hook hearing of it.

        The next press of a key is a new one then, not a repeat. A release that comes
        first still belongs to the press before.
        """
        self.stop()
        # The application can have heard of a press meanwhile, and needs its release.
        self._given_up.clear()
        self._arrivals = KeyPresses()
        for code in self._not_tapped:
            self._keymap.key_presses.expect_new_press(code)

    def stop(self) -> None:
        """Stop waiting: do no tap, hold no layer, and give up what was kept back.

        Only the keys that were pressed before are released, as Windows takes them for
        held.
        """
        self._timer.stop()
        events = list(self._events)
        self._events.clear()
        if self._waiting is not None:
            self._not_tapped.add(self._waiting.code)
        self._waiting = None
        for event in events:
            if event.code is None:
                continue
            if event.is_down:
                self._given_up.add(event.code)
            elif event.code in self._given_up:
                self._given_up.discard(event.code)
            else:
                self._release(event)

    def _note_arrival(self, event: "KeyEvent") -> bool:
        """Follow which keys are held on the keyboard.

        Args:
            event: The event.

        Returns:
            Whether it is a repeat.
        """
        if event.down:
            self._arrivals.down(event.vk)
        else:
            self._arrivals.up(event.vk)
        return self._arrivals.is_repeat

    def _is_behind(self) -> bool:
        """Say whether an event has to go behind others."""
        return self.is_waiting or bool(self._events) or self._is_catching_up

    def _note_repeat(self, code: int, at_ns: int) -> None:
        """Drop a repeat, but keep that the key is still held.

        Args:
            code: The virtual key code of the key.
            at_ns: When it came.
        """
        self._keymap.key_presses.still_down(code, at_ns)
        for event in reversed(self._events):
            if event.code == code:
                event.repeated_ns = at_ns
                break

    def _end_macro(self) -> None:
        """Have a key held that a macro left pressed, as the user goes on.

        A macro ends with a press of the layer keys that are still held.
        """
        while self._waiting is not None and self._waiting.term_ms is None:
            self._hold()
            self._catch_up()

    def _catch_up(self) -> None:
        """Handle what was kept back, up to a key that still has to wait."""
        if self._is_catching_up:
            return
        self._is_catching_up = True
        try:
            while self._waiting is not None or self._events:
                if self._waiting is None:
                    self._tell_late(self._events.popleft())
                elif not self._decide():
                    break
        finally:
            self._is_catching_up = False

    def _decide(self) -> bool:
        """Tap or hold the key that waits, if it is clear by now.

        Returns:
            Whether it was.
        """
        waiting = self._waiting
        assert waiting is not None
        pressed: set[int] = set()
        for event in self._events:
            if event.code is None or waiting.is_over(event.at_ns):
                break
            if event.code == waiting.code:
                if event.is_down:
                    break  # a new press: the release of this one was missed
                self._events.remove(event)
                self._tap(event)
                return True
            if event.is_down:
                pressed.add(event.code)
            elif event.code in pressed:
                break
        else:
            now = now_ns()
            if not waiting.is_over(now):
                self._wait(waiting, now)
                return False
        self._hold()
        return True

    def _wait(self, waiting: _Waiting, now: int) -> None:
        """Await the end of the time, unless that is done already.

        Args:
            waiting: The key that waits.
            now: The time.
        """
        if waiting.term_ms is None or waiting.has_timer:
            return
        waiting.has_timer = True
        left_ns = waiting.at_ns + waiting.term_ms * _NS_PER_MS - now
        self._timer.start(left_ns // _NS_PER_MS + 1, self._time_up)

    def _time_up(self) -> None:
        """Look again when the time is over. The timer can be a little early."""
        if self._keymap.remote_desktop.is_in_front():
            self.stop()
        elif self._waiting is not None:
            self._waiting.has_timer = False
            self._catch_up()

    def _hold(self) -> None:
        """Hold the layer of the key that waits."""
        waiting = self._waiting
        assert waiting is not None
        self._timer.stop()
        self._waiting = None
        self._keymap._modifier |= waiting.layer
        self._not_tapped.add(waiting.code)

    def _tap(self, release: _Event) -> None:
        """Do the tap of the key that waits.

        Args:
            release: Its release. The engine does the tap for that.
        """
        self._timer.stop()
        self._waiting = None
        self._tell_late(release)

    def _tell(self, code: int, *, is_down: bool, is_playback: bool) -> bool:
        """Have the engine handle an event.

        Args:
            code: The virtual key code of the key on the keyboard.
            is_down: Whether it is a press.
            is_playback: Whether it is of a macro played back.

        Returns:
            Whether to keep it from the application.
        """
        keymap = self._keymap
        keymap.key_presses.is_playback = is_playback
        if not is_down:
            if code in self._not_tapped:
                self._not_tapped.discard(code)
                keymap._last_keydown = None  # a repeat can have set it again
            # The application can have got a press that the engine did not hear of.
            is_known = keymap.key_presses.is_down(code)
            is_taken = bool(keymap._on_key_up(code)) and is_known
            is_resent = code in self._resent
            self._resent.discard(code)
        else:
            is_taken = bool(keymap._on_key_down(code))
            if not keymap.key_presses.is_repeat:
                self._resent.discard(code)
                self._not_tapped.discard(code)
                self._start(code, is_playback=is_playback)
            is_resent = code in self._resent
        if is_resent and not is_taken:
            self._send(code, is_down=is_down)
        return is_taken or is_resent

    def _tell_late(self, event: _Event) -> None:
        """Have the engine handle an event that was kept back.

        Args:
            event: The event.
        """
        keymap = self._keymap
        if event.code is None:
            keymap._last_keydown = None
            return
        presses = keymap.key_presses
        presses.event_ns = event.at_ns
        try:
            is_taken = self._tell(
                event.code, is_down=event.is_down, is_playback=event.is_playback
            )
            if not is_taken:
                self._send(event.code, is_down=event.is_down)
                if event.is_down:
                    self._resent.add(event.code)
        except Exception:
            # Those behind it still have to be handled.
            logger.exception("A key that was kept back was not handled.")
        finally:
            presses.event_ns = None
        if event.repeated_ns is not None:
            presses.still_down(event.code, event.repeated_ns)

    def _start(self, code: int, *, is_playback: bool) -> None:
        """Let a key wait that was pressed, if it is one that does.

        Args:
            code: The virtual key code of the key on the keyboard.
            is_playback: Whether it is of a macro played back.
        """
        keymap = self._keymap
        config = keymap.config
        if not isinstance(config, YamlConfig):
            return
        key = keymap._vk_vk_map.get(code, code)
        term_ms = config.time_to_wait(keymap, key)
        if term_ms is None:
            return
        layer = keymap._vk_mod_map[key]
        keymap._modifier &= ~layer
        at_ns = keymap.key_presses.pressed_at_ns
        self._waiting = _Waiting(code, layer, at_ns, None if is_playback else term_ms)

    def _release(self, event: _Event) -> None:
        """Release a key that was pressed before the one that waited.

        Args:
            event: Its release.
        """
        assert event.code is not None
        keymap = self._keymap
        self._resent.discard(event.code)
        is_taken = keymap._on_key_up(event.code)
        if not is_taken and keymap._hook.is_pressed(event.code):
            self._send(event.code, is_down=False)

    def _send(self, code: int, *, is_down: bool) -> None:
        """Send a key event that was kept from the application, as it was.

        Args:
            code: The virtual key code of the key.
            is_down: Whether to press it.
        """
        with self._keymap.get_input_context() as context:
            context.send_key_by_vk(code, down=is_down)
