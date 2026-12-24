"""Puts the clipboard settings of a key assignment file into effect in the history."""

from pathlib import Path
from typing import TYPE_CHECKING

from keyhac.core import log
from keyrein.keymap_file import ClipboardSettings

if TYPE_CHECKING:
    from keyhac.core.clipboard_history import ClipboardHistory

logger = log.getLogger("Clipboard")


def apply_clipboard_settings(
    history: "ClipboardHistory", settings: ClipboardSettings
) -> None:
    """Set the clipboard history, also back to what an earlier load changed.

    Args:
        history: The history.
        settings: What the file says.
    """
    was_off = history.max_items == 0
    # Saving a history that is off would write a file with nothing in it.
    history.persist = settings.persist and settings.max_items > 0
    history.max_items = settings.max_items
    history.max_data_size = settings.max_data_size or type(history).max_data_size
    history.trim()
    if not history.persist:
        _forget_saved(history)
    if was_off and history.max_items > 0:
        # No change will report what is on the clipboard already.
        history.on_clipboard_changed()


def _forget_saved(history: "ClipboardHistory") -> None:
    """Delete the saved history, and what was read from it.

    Args:
        history: The history, which is not to be saved.
    """
    for entry in history.entries():
        if entry.time is None:  # read from the disk
            history.remove(entry)
    # What is left is in no file: it is to be saved when `persist` is set again.
    history.dirty = True
    try:
        Path(history.filename).unlink()
    except FileNotFoundError:
        return
    except OSError as error:
        logger.error(f"Deleting the saved clipboard history failed: {error}")
        return
    logger.info(f"The saved clipboard history was deleted: {history.filename}")
