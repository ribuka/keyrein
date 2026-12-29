"""Sends the items of a list one after another, with time between them.

An application can lose keys that come all at once. Neither the hook nor the main
thread waits meanwhile: a timer brings on the next item.
"""

import datetime
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from desktop_io.const import MODKEY_USER_ALL
from desktop_io.key import KeyCondition
from desktop_io.vk import WIN_VK
from keyhac.core import log
from keyrein.engine_timer import EngineTimer
from keyrein.keymap_actions import Date, Keystroke, Step, Text, Wait
from keyrein.literal_text import LiteralText

if TYPE_CHECKING:
    from keyhac.core.keymap import Keymap

logger = log.getLogger("KeySequence")

_ESCAPE = WIN_VK["ESCAPE"]


def _now() -> datetime.datetime:
    """Tell the time.

    Returns:
        The local time.
    """
    return datetime.datetime.now()


@dataclass(frozen=True)
class _Part:
    """What is sent in one go.

    Attributes:
        pause_ms: How long to wait before it.
        steps: What to send; none at the end of a list, which is a wait alone.
    """

    pause_ms: int
    steps: tuple[Step, ...]


def _parts(steps: Sequence[Step | Wait], delay_ms: int) -> tuple[_Part, ...]:
    """Divide a list where time is to pass.

    Args:
        steps: The items.
        delay_ms: How long to wait where no wait is written, but before the first.

    Returns:
        The parts, the last of them without items.
    """
    parts: list[_Part] = []
    unwritten = 0
    written: list[int] = []
    for step in steps:
        if isinstance(step, Wait):
            written.append(step.milliseconds)
            continue
        pause = sum(written) if written else unwritten
        if parts and not pause:
            parts[-1] = _Part(parts[-1].pause_ms, (*parts[-1].steps, step))
        else:
            parts.append(_Part(pause, (step,)))
        unwritten, written = delay_ms, []
    return (*parts, _Part(sum(written) if written else unwritten, ()))


class Send:
    """Sends keys and text: a single one at once, a list with time in between."""

    def __init__(
        self,
        keymap: "Keymap",
        steps: tuple[Step | Wait, ...],
        code: int,
        delay_ms: int,
        *,
        repeats: bool,
    ) -> None:
        """Keep what to send.

        Args:
            keymap: The engine that sends it.
            steps: What to send, in order.
            code: The virtual key code of the key this is assigned to.
            delay_ms: How long to wait where no wait is written.
            repeats: Whether to send a list again while the key is held.
        """
        self._keymap = keymap
        self._steps = steps
        self._code = code
        self._repeats = repeats
        self._parts = _parts(steps, delay_ms)
        #: Of the last press. Lists that wait to be sent keep that of their own.
        self._literal_text = LiteralText(keymap)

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
        """Send it for the key event that is handled, or as chosen from a list."""
        # The key pressed last is another one when this was chosen from a list.
        is_pressed_last = self._keymap._last_keydown == self._code
        self.start(is_repeat=is_pressed_last and self._keymap.key_presses.is_repeat)

    def start(self, *, is_repeat: bool) -> None:
        """Send it, whatever the last key event was.

        Args:
            is_repeat: Whether it is for a repeat of a key that is held.
        """
        keymap = self._keymap
        if not is_repeat:
            self._literal_text = LiteralText(keymap)
        if len(self._steps) == 1:
            self._send_at_once()
            return
        if is_repeat and not self._repeats:
            return
        if not is_repeat:
            keymap.key_sequences.hold(self._code, self)
        if keymap.key_presses.is_playback:
            # The macro does not wait: its next keys would come in between.
            self._send_at_once()
        else:
            keymap.key_sequences.start(
                self._parts, self._literal_text, is_repeat=is_repeat
            )

    def _send_at_once(self) -> None:
        """Send all of it without waiting."""
        steps = [step for step in self._steps if not isinstance(step, Wait)]
        _send(self._keymap, steps, self._literal_text)


class KeySequences:
    """The lists that are being sent, one at a time. There is one in an engine.

    Its methods can be called at any time on the main thread.
    """

    def __init__(self, keymap: "Keymap") -> None:
        """Start with nothing to send.

        Args:
            keymap: The engine.
        """
        self._keymap = keymap
        #: What is left of each list, and what types its texts. The first one is
        #: being sent.
        self._lists: deque[tuple[Iterator[_Part], LiteralText]] = deque()
        self._timer = EngineTimer(keymap, self.cancel)
        #: By key code: the list the last press of the key sent, for its repeats, and
        #: the layers held then.
        self._held: dict[int, tuple[Send, int]] = {}

    def hold(self, code: int, action: Send) -> None:
        """Note the list that a press of a key sends.

        Args:
            code: The virtual key code of the key.
            action: What sends the list.
        """
        self._held[code] = action, self._keymap._modifier & MODKEY_USER_ALL

    def repeat_of(self, key: KeyCondition) -> Callable[[], None] | None:
        """Give what a key held down does again, in any window.

        Args:
            key: The key event, which is a repeat.

        Returns:
            The action, or None when the key sent no list, or the layer it was sent in
            is not held any more. The key is looked up anew then, as any other.
        """
        action, layers = self._held.get(key.vk, (None, 0))
        if action is None or layers & ~key.mod:
            return None
        return partial(action.start, is_repeat=True)

    def before_press(self, code: int) -> None:
        """Look at a press before the assignment of the key is looked up.

        Args:
            code: The virtual key code of the key, which is no repeat.
        """
        self._held.pop(code, None)
        if not self._keymap.key_presses.is_playback:
            self.stop_on_escape(code)

    def stop_on_escape(self, code: int) -> None:
        """Send no more of any list when Esc is pressed.

        Args:
            code: The virtual key code of a key pressed on the keyboard.
        """
        if code == _ESCAPE:
            self._stop()

    def start(
        self, parts: Sequence[_Part], literal_text: LiteralText, *, is_repeat: bool
    ) -> None:
        """Send a list after those that were started before.

        Args:
            parts: The list.
            literal_text: What types its texts.
            is_repeat: Whether it is for a repeat of a key that is held. Then it is
                only sent when no other list is.
        """
        with self._keymap._lock:
            is_busy = bool(self._lists)
            if is_busy and is_repeat:
                return
            self._lists.append((iter(parts), literal_text))
            if not is_busy:
                self._go_on()

    def cancel(self) -> None:
        """Send no more of any list, and forget the keys held down."""
        self._stop()
        self._held.clear()

    def _stop(self) -> None:
        """Send no more of any list. The keys held down stay those of their lists."""
        self._timer.stop()
        self._lists.clear()

    def _go_on(self) -> None:
        """Send what is due, up to the next wait."""
        while self._lists:
            parts, _literal_text = self._lists[0]
            part = next(parts, None)
            if part is None:
                self._lists.popleft()
            elif part.pause_ms:
                self._timer.start(part.pause_ms, partial(self._time_up, part))
                return
            else:
                self._send_part(part)

    def _time_up(self, part: _Part) -> None:
        """Send what was waited for, and go on.

        Args:
            part: The part.
        """
        self._send_part(part)
        self._go_on()

    def _send_part(self, part: _Part) -> None:
        """Send a part, or give up its list.

        Args:
            part: A part of the first list.
        """
        if not part.steps:
            return
        if self._keymap.remote_desktop.is_in_front():
            self._lists.popleft()
            return
        _rest, literal_text = self._lists[0]
        hook = self._keymap._hook
        failures = hook.send_failures
        try:
            _send(self._keymap, part.steps, literal_text)
        except Exception:
            logger.exception("The rest of a list was not sent.")
        else:
            if hook.send_failures == failures:
                return
            logger.error("The rest of a list was not sent.")
        self._lists.popleft()


def _send(keymap: "Keymap", steps: Sequence[Step], literal_text: LiteralText) -> None:
    """Send keys and text in one go.

    Args:
        keymap: The engine that sends it.
        steps: What to send, in order.
        literal_text: What types the texts.
    """
    with keymap.get_input_context() as context:
        for step in steps:
            if isinstance(step, Keystroke):
                context.send_key(step.key)
                literal_text.key_sent(step.key)
            elif isinstance(step, Text):
                literal_text.send(context, step.text)
            elif isinstance(step, Date):
                literal_text.send(context, _now().strftime(step.format))
