"""Loads the configuration at start-up, in the right order with the clipboard history."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from keyhac.core.clipboard_history import ClipboardHistory
    from keyhac.core.keymap import Keymap


def load_first_configuration(keymap: "Keymap", history: "ClipboardHistory") -> None:
    """Load the configuration, then take in what is on the clipboard.

    Taking it in first would cut the history to the default length, and what
    is cut is gone. When the configuration does not load, whether there is to be a
    history is not known, so nothing is recorded or saved until one loads.

    Args:
        keymap: The engine.
        history: Its clipboard history, as restored from the disk.
    """
    if not keymap.configure():
        history.persist = False
        # Off, but not trimmed: what was restored may be wanted once a file loads.
        history.max_items = 0
        return
    # What is on the clipboard at start-up is the current content, though no
    # change will report it: the provider's change counter starts from now.
    history.on_clipboard_changed()
