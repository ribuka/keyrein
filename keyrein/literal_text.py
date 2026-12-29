"""Types text so that the IME leaves it as it is.

Microsoft IME takes a hyphen that is typed as a character for the key, and makes it a
long vowel mark. So the IME is turned off for the text, by the keys for it: they reach
the application in the order they are sent, so nothing has to be waited for.
"""

from typing import TYPE_CHECKING

from keyrein.key_presses import now_ns
from keyrein.keymap_actions import IME_KEYS

if TYPE_CHECKING:
    from desktop_io.input import InputContext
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

    def key_sent(self, key: str) -> None:
        """Note a key that is sent for the same press.

        Args:
            key: The key expression.
        """
        for state, name in IME_KEYS.items():
            if key.lower() == name.lower():
                self._know(is_on=state == "on")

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
        known_at = self._known_at_ns
        if known_at is None or now_ns() - known_at > _KNOWN_NS:
            # Asked in the hook: the keys pressed next would overtake the text if
            # another thread did. An application that hangs is given 100 ms.
            self._know(is_on=bool(self._keymap.get_ime_status()))
        else:
            self._know(is_on=self._ime_is_on)
        return self._ime_is_on

    def _know(self, *, is_on: bool) -> None:
        """Note the state of the IME, as of now.

        Args:
            is_on: Whether it is on.
        """
        self._ime_is_on = is_on
        self._known_at_ns = now_ns()
