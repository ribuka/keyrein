"""Toggles the IME without holding up the keyboard.

The state is asked of the application, which can take its time to answer, while
Windows takes out a keyboard hook that does. So another thread asks.
"""

import threading
from collections import deque
from typing import TYPE_CHECKING

from keyhac.core import log

if TYPE_CHECKING:
    from desktop_io.platform.base import ImeProvider
    from keyhac.core.keymap import Keymap

logger = log.getLogger("ToggleIme")


class _Toggler:
    """Toggles the IMEs it is given one by one, in order, on a thread of its own.

    Not a `ThreadedAction`: that takes Esc from the application while it runs, to
    be stopped by it, and a question to an application cannot be stopped.
    """

    def __init__(self) -> None:
        """Start with nothing to do."""
        self._lock = threading.Lock()
        self._waiting: deque[ImeProvider] = deque()
        self._is_running = False

    def request(self, ime: "ImeProvider") -> None:
        """Toggle an IME after those asked for before.

        Args:
            ime: The IME of a window.
        """
        with self._lock:
            if not self._is_running:
                try:
                    threading.Thread(target=self._run, daemon=True).start()
                except RuntimeError:
                    logger.warning("The IME was not toggled: no thread was started.")
                    return
                self._is_running = True
            self._waiting.append(ime)

    def _run(self) -> None:
        """Do what waits, and end."""
        while (ime := self._next()) is not None:
            try:
                _toggle(ime)
            except Exception:
                logger.exception("Toggling the IME failed.")

    def _next(self) -> "ImeProvider | None":
        """Take the next one.

        Returns:
            The IME, or None when the thread is to end.
        """
        with self._lock:
            if self._waiting:
                return self._waiting.popleft()
            self._is_running = False
            return None


def _toggle(ime: "ImeProvider") -> None:
    """Read the state, and set the other one.

    Args:
        ime: The IME. Not asked through the engine, which would go back to the
            thread of the hook.
    """
    is_on = ime.get_status()
    if is_on is None:
        logger.warning("The IME was not toggled: its state could not be read.")
    elif not ime.set_status(not is_on):
        logger.warning("The IME did not take the change.")


#: One for all keys, so that each change starts from what the one before it left.
_toggler = _Toggler()


class ToggleIme:
    """Turns the IME on when it is off, and off when it is on."""

    def __init__(self, keymap: "Keymap", code: int) -> None:
        """Keep the engine and the key.

        Args:
            keymap: What knows the IME and the keys held down.
            code: The virtual key code of the key this is assigned to.
        """
        self._keymap = keymap
        self._code = code
        #: The number of the press, and the IME at that time.
        self._noted: tuple[int, ImeProvider | None] = (-1, None)

    def __repr__(self) -> str:
        """Describe it for the log and the list of key bindings.

        Returns:
            Its name.
        """
        return "ToggleIme()"

    def note_press(self) -> None:
        """Remember the window for a tap: that is told only when the key is released."""
        self._noted = (self._keymap.key_presses.count, self._ime())

    def __call__(self) -> None:
        """Ask for it, for the window that had the focus at the press."""
        keymap = self._keymap
        presses = keymap.key_presses
        # The key pressed last is another one when this was chosen from a list, and
        # none when it is a tap: that comes with the release.
        if keymap._last_keydown == self._code and presses.is_repeat:
            return
        count, noted = self._noted
        ime = noted if count == presses.count else self._ime()
        if ime is None:
            logger.warning("The IME was not toggled: no window has the focus.")
        else:
            _toggler.request(ime)

    def _ime(self) -> "ImeProvider | None":
        """Find the IME of the window that has the focus now.

        Returns:
            The IME, or None when no window has it.
        """
        provider = self._keymap.ime_provider
        return provider.for_current_window() if provider is not None else None
