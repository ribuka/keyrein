"""Does the action of a key for a press that can be over by now.

A tap is only told from something else later: when no second one came, or when the key
is released. The engine does an action for the key event it handles.
"""

from typing import TYPE_CHECKING

from desktop_io.key import KeyTable
from desktop_io.uitree import Unresponsive
from keyhac.core import log
from keyrein.key_expressions import add_modifiers
from keyrein.key_sequence import Send
from keyrein.toggle_ime import ToggleIme

if TYPE_CHECKING:
    from desktop_io.platform.base import ImeProvider
    from keyhac.core.keymap import Keymap

logger = log.getLogger("LateAction")


def do_late(
    keymap: "Keymap",
    action: object,
    held: int,
    ime: "ImeProvider | None",
    *,
    is_repeat: bool = False,
) -> None:
    """Do an action as the engine does it.

    Args:
        keymap: The engine.
        action: The value of a key table.
        held: The bits of the modifiers to pass on to a key that is sent.
        ime: The IME of the window that had the focus at the press.
        is_repeat: Whether it is for a repeat of that press.
    """
    try:
        if isinstance(action, str):
            with keymap.get_input_context() as context:
                context.send_key(add_modifiers(action, held))
        elif isinstance(action, KeyTable):
            keymap._enter_multi_stroke(action)
        elif isinstance(action, ToggleIme):
            action.toggle(ime)
        elif isinstance(action, Send):
            action.start(is_repeat=is_repeat)
        elif callable(action):
            action()
    except Unresponsive as error:
        logger.warning(f"{action!r} stopped: {error}")
    except Exception:
        # The keys that come after it still have to do their own.
        logger.exception(f"{action!r} failed.")
