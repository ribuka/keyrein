"""Puts a key assignment file into effect in Keyhac's engine.

The keys written in the file go into key tables, by ``key_tables``. What a layer
does with the other combinations of keys and modifiers is decided here when one is
pressed: a table of all of them would hold more than a thousand per layer.
"""

import contextlib
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from desktop_io.const import (
    MODKEY_PLANE_BITS,
    MODKEY_USER0,
    MODKEY_USER_ALL,
)
from desktop_io.key import KeyCondition
from desktop_io.vk import WIN_VK
from keyhac.core import permissions
from keyrein.blocked_keys import blocking, releasing
from keyrein.clipboard_settings import apply_clipboard_settings
from keyrein.double_tap import TapKey
from keyrein.key_expressions import add_modifiers
from keyrein.keymap_file import Layer, read_keymap
from keyrein.timed_tap import TimedTap

if TYPE_CHECKING:
    from keyhac.core.keymap import Keymap


#: The keys that open a menu when they are tapped alone.
_MENU_KEYS = tuple(WIN_VK[name] for name in ("LMENU", "RMENU", "LWIN", "RWIN"))
#: Keys to press in between, so that they do not.
_HARMLESS_KEYS = (WIN_VK["LCONTROL"], WIN_VK["RCONTROL"])

#: What was read last of each default configuration, by its path.
_templates: dict[str, bytes] = {}
#: What was read last of each configuration, by its path.
_last_read: dict[str, bytes] = {}

#: What to load in place of the files, by their paths. See `loading`.
_given: dict[str, bytes] = {}


@dataclass(frozen=True)
class WaitedTap:
    """What a key does if it turns out to be tapped.

    Attributes:
        action: The value of a key table.
        held: The bits of the modifiers to pass on to a key that is sent.
        term_ms: How long the key can be held and still count as tapped.
    """

    action: object
    held: int
    term_ms: int


class YamlConfig:
    """A key assignment file, used by the engine as it uses Keyhac's ``Config``."""

    def __init__(self, config_path: str, template_path: str) -> None:
        """Read the file, or copy the template there when it does not exist.

        Within `loading`, the file is left alone.

        Args:
            config_path: The file.
            template_path: What to copy.

        Raises:
            KeymapFileError: When the file has mistakes.
            OSError: When a file cannot be read or written.
        """
        with contextlib.suppress(OSError):
            _template(template_path)  # to be there when both files are deleted
        path = Path(config_path)
        content = _given.get(config_path)
        if content is None:
            if not path.exists():
                create_from_template(config_path, template_path)
            content = path.read_bytes()
        _last_read[config_path] = content
        self._file = read_keymap(path, content)
        #: The codes of the keys that wait for whether they are tapped or held.
        self._waiting_keys: frozenset[int] = frozenset()

    @property
    def pass_to_remote_desktop(self) -> bool:
        """Whether keys go unchanged to a PC shown by Remote Desktop."""
        return self._file.pass_to_remote_desktop

    def call(self, _name: str, keymap: "Keymap") -> None:
        """Set up the engine.

        Args:
            _name: The function the engine calls in a Python configuration.
            keymap: The engine, with no assignments yet.
        """
        # Not at the top: Keyhac's actions import the engine, which imports this.
        from keyrein.key_tables import KeyTables

        tables = KeyTables(keymap, self._file)
        tables.define()
        self._waiting_keys = tables.waiting_keys
        if keymap.clipboard_history is not None:
            apply_clipboard_settings(keymap.clipboard_history, self._file.clipboard)

    def on_press(self, keymap: "Keymap", code: int) -> bool:
        """Look at a press before anything is done with it.

        Args:
            keymap: The engine, which has told its `KeyPresses` of the press.
            code: The virtual key code of the key on the keyboard.

        Returns:
            Whether it `stays_blocked`.
        """
        code = keymap._vk_vk_map.get(code, code)
        presses = keymap.key_presses
        if not presses.is_repeat:
            provider = keymap.ime_provider
            presses.ime = provider.for_current_window() if provider else None
            keymap.tap_wait.before_press(code, lambda: self._assigned(keymap, code))
            # Still there when the release was missed.
            keymap.blocked_keys.discard(code)
            # After the tap that waited, which can be a list as well.
            keymap.key_sequences.before_press(code)
        return self.stays_blocked(keymap, code)

    def stays_blocked(self, keymap: "Keymap", code: int) -> bool:
        """Say whether the event is a repeat that does nothing.

        It is one of a press kept from the application, or of the first of two taps
        while the second is awaited. Asked before the assignments: the key can have
        another one by now, as the layer was released or the wait for a second key is
        over.

        Args:
            keymap: The engine.
            code: The virtual key code of the key, after a replacement.

        Returns:
            Whether it is to do nothing.
        """
        return keymap.key_presses.is_repeat and (
            code in keymap.blocked_keys or keymap.tap_wait.is_for(code)
        )

    def layer_action(self, keymap: "Keymap", key: KeyCondition) -> object | None:
        """Answer for a key that no assignment matches as it was pressed.

        Args:
            keymap: The engine.
            key: The key, with the modifiers held.

        Returns:
            What to do as a value of a key table, or None to leave the key alone.
        """
        if key.oneshot:
            return None
        if not key.down:
            return releasing(keymap, key.vk)
        is_modifier = key.vk in keymap._vk_mod_map
        if keymap._multi_stroke_keytable is not None and not is_modifier:
            return blocking(keymap, key.vk)  # a second key that is not in the file
        layer = self._active_layer(key.mod)
        if layer is None:
            return None
        held = key.mod & ~MODKEY_USER_ALL
        action = _without_held_modifiers(keymap, key)
        if isinstance(action, str):
            return add_modifiers(action, held)
        if isinstance(action, TapKey):
            return action.pressed(held)
        if action is not None:
            return action
        if layer.blocks_unlisted and not is_modifier:
            return blocking(keymap, key.vk)
        return None

    def _assigned(self, keymap: "Keymap", code: int) -> object | None:
        """Look up what a key does now, in the window that has the focus now.

        Args:
            keymap: The engine.
            code: The virtual key code of a key that is no modifier.

        Returns:
            The value of the key table, or None when the key is not assigned.
        """
        keymap._check_focus_change()
        key = KeyCondition(code, keymap._modifier)
        action = keymap._unified_keytable.get(key)
        if action is None and self._active_layer(key.mod) is not None:
            return _without_held_modifiers(keymap, key)
        return action

    def rules_out_tap(self, keymap: "Keymap", code: int) -> bool:
        """Say whether the key released now does not count as tapped.

        A key held too long does not. A macro does not keep how long a key was held,
        so its keys never are. Nor does a key that a macro pressed and the user
        releases: a macro ends with a press of the modifiers and layer keys that are
        still held, which is no new press of the user.

        Args:
            keymap: The engine, which has told its `KeyPresses` of the release. A
                modifier is still held.
            code: The virtual key code of the key, after a replacement.

        Returns:
            Whether it is to do no tap.
        """
        presses = keymap.key_presses
        if presses.is_playback:
            return False
        tap = keymap._unified_keytable.get(_tap_of(keymap, code))
        limit_ms = self._term_ms(tap)
        return presses.pressed_by_playback or presses.held_ns > limit_ms * 1_000_000

    def waited_tap(self, keymap: "Keymap", code: int) -> WaitedTap | None:
        """Look up what to wait for when a key is pressed that can hold a layer.

        Args:
            keymap: The engine, before it does anything with the press.
            code: The virtual key code of the key, after a replacement.

        Returns:
            The tap it would do, with the assignments and the modifiers of now. None
            when nothing is to wait: it holds its layer at once, has another assignment
            now, or cannot do a tap now.
        """
        table, held = keymap._unified_keytable, keymap._modifier
        if code not in self._waiting_keys or KeyCondition(code, held) in table:
            return None
        tap = table.get(KeyCondition(code, held, oneshot=True))
        if tap is not None:
            return WaitedTap(tap, 0, self._term_ms(tap))
        tap = table.get(KeyCondition(code, oneshot=True))
        # Only a key takes modifiers along, and there is no tap within a layer.
        if held & MODKEY_USER_ALL or not isinstance(tap, str):
            return None
        return WaitedTap(tap, held, self._term_ms(tap))

    def _term_ms(self, tap: object | None) -> int:
        """Tell how long a key can be held and still count as tapped.

        Args:
            tap: The value of a key table for the tap; None when there is none.

        Returns:
            The time of its own, or that of the settings, in milliseconds.
        """
        return tap.term_ms if isinstance(tap, TimedTap) else self._file.tapping_term

    def before_tap(self, keymap: "Keymap", code: int) -> None:
        """Release a modifier that was tapped alone, before its tap is done.

        The engine does the tap before Windows gets the release: a key sent would
        come with the modifier. Alt and Win also open a menu when they are pressed
        and released with nothing in between, so a tap of Ctrl goes there.

        Args:
            keymap: The engine, with the modifier still held.
            code: The virtual key code of the key being released.
        """
        is_modifier = code in keymap._vk_mod_map
        is_tapped = _tap_of(keymap, code) in keymap._unified_keytable
        is_pressed = keymap._hook.is_pressed
        if not (is_modifier and is_tapped and is_pressed(code)):
            return
        with keymap.get_input_context() as context:
            if code in _MENU_KEYS:
                # Not one that is held: its release would end that.
                for ctrl in [key for key in _HARMLESS_KEYS if not is_pressed(key)][:1]:
                    context.send_key_by_vk(ctrl, down=True)
                    context.send_key_by_vk(ctrl, down=False)
            context.send_key_by_vk(code, down=False)

    def _active_layer(self, mod: int) -> Layer | None:
        """Find the layer that is held.

        Args:
            mod: The modifiers held.

        Returns:
            The layer, or None when there is none or more than one.
        """
        active = [
            layer
            for index, layer in enumerate(self._file.layers)
            if mod & _on_both_sides(MODKEY_USER0 << index)
        ]
        return active[0] if len(active) == 1 else None


def _tap_of(keymap: "Keymap", code: int) -> KeyCondition:
    """Name the tap of a key as the engine looks it up after the release.

    Args:
        keymap: The engine, with the key still held if it is a modifier.
        code: The virtual key code of the key.

    Returns:
        The tap, with the other modifiers held.
    """
    own = keymap._vk_mod_map.get(code, 0)
    return KeyCondition(code, keymap._modifier & ~own, oneshot=True)


def _without_held_modifiers(keymap: "Keymap", key: KeyCondition) -> object | None:
    """Look up a key of a layer that no assignment matches with the modifiers held.

    Args:
        keymap: The engine.
        key: The key, with the modifiers held.

    Returns:
        The value of the key table, or None when there is none either.
    """
    layer_only = KeyCondition(key.vk, key.mod & MODKEY_USER_ALL)
    return keymap._unified_keytable.get(layer_only)


@contextlib.contextmanager
def loading(config_path: str, content: bytes) -> Generator[None]:
    """Have the engine load what was just read of a configuration.

    An editor can save it again before the engine opens it. The engine would load a
    part of it, or write the default one over it when it is gone for a moment.

    Args:
        config_path: The file, as the engine was given it.
        content: What was in it.

    Yields:
        Nothing; the engine is to load within.
    """
    _given[config_path] = content
    try:
        yield
    finally:
        del _given[config_path]


def last_read(config_path: str) -> bytes | None:
    """Tell what the engine found in a configuration when it last loaded it.

    Args:
        config_path: The file, as the engine was given it.

    Returns:
        Its content, also when it had mistakes, or None when it was never read. A
        file that could not be read does not count.
    """
    return _last_read.get(config_path)


def _template(path: str) -> bytes:
    """Read the default configuration, and keep it for when it is deleted.

    Args:
        path: The file.

    Returns:
        Its content, or what was read last when it cannot be read now.

    Raises:
        OSError: When it cannot be read, and was not read before.
    """
    try:
        _templates[path] = Path(path).read_bytes()
    except OSError:
        if path not in _templates:
            raise
    return _templates[path]


def create_from_template(config_path: str, template_path: str) -> None:
    """Write a configuration that does not exist, or was deleted.

    It can be the default one itself, so what was read of that before is used.

    Args:
        config_path: The file to write.
        template_path: The default configuration.

    Raises:
        OSError: When a file cannot be read or written.
    """
    content = _template(template_path)
    permissions.ensure_private_dir(str(Path(config_path).parent))
    with permissions.open_private(config_path, "wb") as file:
        file.write(content)


def _on_both_sides(modifier: int) -> int:
    """Name the bits the engine sets while a user modifier is held.

    Args:
        modifier: The bit that stands for either side.

    Returns:
        The bits of the left and the right side.
    """
    left = modifier << MODKEY_PLANE_BITS
    return left | left << MODKEY_PLANE_BITS
