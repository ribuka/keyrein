"""Leaves the keys pressed on a screen of Remote Desktop to the PC it shows.

The keyrein of that PC handles them. Handled here, they would switch the IME of this
PC, and an assignment for one application could not tell those of that PC apart.
"""

from typing import TYPE_CHECKING

from keyrein.key_presses import KeyPresses
from keyrein.yaml_config import YamlConfig

if TYPE_CHECKING:
    from desktop_io.platform.base import KeyEvent
    from keyhac.core.keymap import Keymap

#: The Remote Desktop Connection that comes with Windows, without ``.exe``.
_CLIENT = "mstsc"


class RemoteDesktop:
    """Which of the keys held down go to the other PC.

    That is decided when a key is pressed and stays so until it is released. Else a
    window that comes to the front meanwhile would get a release without its press,
    and the other one would keep the key held down.
    """

    def __init__(self, keymap: "Keymap") -> None:
        """Start with no key held.

        Args:
            keymap: The engine that is not to see the keys of the other PC.
        """
        self._keymap = keymap
        # Not the engine's: that one does not hear of the keys left alone.
        self._presses = KeyPresses()
        #: The keys held down, with whether they go to the other PC.
        self._left_alone: dict[int, bool] = {}

    def is_in_front(self) -> bool:
        """Say whether a key pressed now is for the other PC.

        Takes about 24 microseconds, so a key hook callback can ask.

        Returns:
            False also when the file says to handle these keys as any other, and
            while a list of keyrein takes the keys.
        """
        keymap = self._keymap
        config = keymap.config
        if not isinstance(config, YamlConfig) or not config.pass_to_remote_desktop:
            return False
        if keymap._modal_input is not None:
            return False
        window = keymap.get_active_window()
        name = window.app_name if window is not None else None
        return name is not None and name.lower().removesuffix(".exe") == _CLIENT

    def takes(self, event: "KeyEvent") -> bool:
        """Follow a key event, and say whether the engine is to leave it alone.

        An Esc also ends the lists that are being sent, wherever it goes.

        Args:
            event: Any key event, before the engine does anything with it.

        Returns:
            Whether the key was pressed on the screen of the other PC.
        """
        with self._keymap._lock:
            in_front = self.is_in_front()
            if in_front:
                self._stop_waiting()
            code = event.vk
            if not event.down:
                self._presses.up(code)
                return self._left_alone.pop(code, False)
            self._presses.down(code)
            hold_wait = self._keymap.hold_wait
            if not self._presses.is_repeat or hold_wait.is_pressed_anew(code):
                self._left_alone[code] = in_front
                if in_front:
                    hold_wait.forget(code)
                if event.kind == "real":
                    # The engine does not hear of an Esc that goes to the other PC,
                    # nor of one that stops a `ThreadedAction`.
                    replaced = self._keymap._vk_vk_map.get(code, code)
                    self._keymap.key_sequences.stop_on_escape(replaced)
            return self._left_alone[code]

    def _stop_waiting(self) -> None:
        """End what the engine waits for, without doing it.

        No modifier is released, as one can be held to switch windows: Alt + Tab
        would end with the release of Alt.
        """
        keymap = self._keymap
        keymap._last_keydown = None
        keymap.tap_wait.stop()
        keymap.hold_wait.cancel()
        keymap._leave_multi_stroke()
