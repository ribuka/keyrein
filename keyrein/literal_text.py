"""Types text so that the IME leaves it as it is.

Microsoft IME takes a hyphen that is typed as a character for the key, and makes it a
long vowel mark. So the IME is turned off for the text, by the keys for it: they reach
the application in the order they are sent, so nothing has to be waited for.
"""

from typing import TYPE_CHECKING

from desktop_io.vk import get_key_names
from keyrein.key_presses import now_ns
from keyrein.keymap_actions import IME_KEYS

if TYPE_CHECKING:
    from desktop_io.input import InputContext
    from desktop_io.platform.base import Window
    from keyhac.core.keymap import Keymap

#: What the IME changes when it is on.
_CHANGED = "-"
#: How long the state of the IME is taken for known. Asked while the application is
#: still at the keys sent before, it would be the state in the middle of them.
_KNOWN_NS = 200_000_000


class LiteralText:
    """Types the texts of one press of a key, its repeats included."""

    def __init__(self, keymap: "Keymap") -> None:
        """Start without knowing the state of the IME.

        Args:
            keymap: The engine that sends the text.
        """
        self._keymap = keymap
        self._ime_is_on = False
        self._known_at_ns: int | None = None
        self._window: Window | None = None

    def key_sent(self, key: str) -> None:
        """Note a key that is sent for the same press.

        Args:
            key: The key expression, which was right to send.
        """
        if "-" in key:
            return
        names = get_key_names()
        code = names.str_to_vk(key.strip())
        for state, name in IME_KEYS.items():
            if code == names.str_to_vk(name):
                self._know(self._keymap.get_active_window(), is_on=state == "on")

    def send(self, context: "InputContext", text: str) -> None:
        """Type a text.

        Args:
            context: What takes it, and sends it later.
            text: The text.
        """
        if _CHANGED in text and self._goes_through_ime():
            context.send_key(IME_KEYS["off"])
            context.send_text(text)
            context.send_key(IME_KEYS["on"])
        else:
            context.send_text(text)

    def _goes_through_ime(self) -> bool:
        """Say whether an IME that is on gets the text.

        Returns:
            False also when the state cannot be told: an IME that is off must not be
            turned on.
        """
        if self._keymap._modal_input is not None:
            # A list of keyrein takes the text, not the window with the focus.
            return False
        window = self._keymap.get_active_window()
        if not self._is_known_in(window):
            # Asked in the hook: the keys pressed next would overtake the text if
            # another thread did. An application that hangs is given 100 ms.
            self._know(window, is_on=bool(self._keymap.get_ime_status()))
        else:
            self._know(window, is_on=self._ime_is_on)
        return self._ime_is_on

    def _is_known_in(self, window: "Window | None") -> bool:
        """Say whether the state still holds. Each window has its own.

        Args:
            window: The window in front; None when there is none.

        Returns:
            Whether it does not have to be asked for.
        """
        known_at = self._known_at_ns
        return (
            known_at is not None
            and now_ns() - known_at <= _KNOWN_NS
            and window == self._window
        )

    def _know(self, window: "Window | None", *, is_on: bool) -> None:
        """Note the state of the IME, as of now.

        Args:
            window: The window in front; None when there is none.
            is_on: Whether it is on.
        """
        self._window = window
        self._ime_is_on = is_on
        self._known_at_ns = now_ns()
