"""A wait that ends on the main thread, where the engine handles the keys."""

import threading
from collections.abc import Callable
from typing import TYPE_CHECKING

from desktop_io.uitree import one_timeout_per_key_event

if TYPE_CHECKING:
    from keyhac.core.keymap import Keymap


class EngineTimer:
    """Does something later, unless keyrein is not to handle keys by then.

    There is one wait at a time. Its methods can be called at any time on the main
    thread.
    """

    def __init__(self, keymap: "Keymap", interrupted: Callable[[], None]) -> None:
        """Start without waiting.

        Args:
            keymap: The engine.
            interrupted: Called instead when the time is over and the keyboard hook is
                out, or the dev keyrein runs. It is to stop this timer as well.
        """
        self._keymap = keymap
        self._interrupted = interrupted
        self._timer: threading.Timer | None = None

    def start(self, milliseconds: int, function: Callable[[], None]) -> None:
        """Wait anew. What was waited for before is not done.

        Args:
            milliseconds: How long.
            function: What to do then, with the engine locked.
        """
        self.stop()
        timer = threading.Timer(
            milliseconds / 1000,
            lambda: self._keymap.call_on_main_thread(
                lambda: self._time_up(timer, function)
            ),
        )
        timer.daemon = True
        timer.start()
        self._timer = timer

    def stop(self) -> None:
        """Stop waiting, and do nothing."""
        if self._timer is not None:
            self._timer.cancel()
        self._timer = None

    def _time_up(self, timer: threading.Timer, function: Callable[[], None]) -> None:
        """Do what was waited for.

        Args:
            timer: The timer the time was for. Another one can be on by now.
            function: What to do.
        """
        keymap = self._keymap
        with keymap._lock, one_timeout_per_key_event():
            stands_aside = keymap._stands_aside
            if not keymap._hook.installed or (stands_aside and stands_aside()):
                self._interrupted()
            if self._timer is timer:
                self._timer = None
                function()
