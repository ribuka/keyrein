"""Puts a key assignment file into effect in Keyhac's engine.

A layer is one of the engine's user modifiers, which no application sees. The
keys written in the file go into a key table. What a layer does with the other
combinations of keys and modifiers is decided when one is pressed: a table of
all of them would hold more than a thousand per layer.
"""

import contextlib
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from desktop_io.const import (
    MODKEY_PLANE_BITS,
    MODKEY_USER0,
    MODKEY_USER_ALL,
)
from desktop_io.key import KeyCondition, KeyTable
from desktop_io.vk import WIN_VK
from keyhac.core import permissions
from keyrein.key_expressions import add_modifiers, parse_key
from keyrein.keymap_actions import Assignment
from keyrein.keymap_file import KeymapFile, Layer, read_keymap_file

if TYPE_CHECKING:
    from keyhac.core.keymap import Keymap


#: The engine takes no Windows key as a user modifier, so one that holds a layer is
#: replaced by a key code that no keyboard sends (as Keyhac's default configuration
#: does it).
_STAND_INS = {WIN_VK["LWIN"]: 235, WIN_VK["RWIN"]: 218}

#: The keys that open a menu when they are tapped alone.
_MENU_KEYS = tuple(WIN_VK[name] for name in ("LMENU", "RMENU", "LWIN", "RWIN"))

#: The condition that holds in every window.
_ANYWHERE = {"focus_path_pattern": "*"}

#: What was read last of each default configuration, by its path.
_templates: dict[str, bytes] = {}


class YamlConfig:
    """A key assignment file, used by the engine as it uses Keyhac's ``Config``."""

    def __init__(self, config_path: str, template_path: str) -> None:
        """Read the file, or copy the template there when it does not exist.

        Args:
            config_path: The file.
            template_path: What to copy.

        Raises:
            KeymapFileError: When the file has mistakes.
        """
        with contextlib.suppress(OSError):
            _template(template_path)  # to be there when both files are deleted
        path = Path(config_path)
        if not path.exists():
            create_from_template(config_path, template_path)
        self._file = read_keymap_file(path)

    def call(self, _name: str, keymap: "Keymap") -> None:
        """Set up the engine.

        Args:
            _name: The function the engine calls in a Python configuration.
            keymap: The engine, with no assignments yet.
        """
        _KeyTables(keymap, self._file).define()
        self._set_clipboard_history(keymap)

    def _set_clipboard_history(self, keymap: "Keymap") -> None:
        """Set the clipboard history, also back to what an earlier load changed.

        Args:
            keymap: The engine.
        """
        history = keymap.clipboard_history
        if history is None:
            return
        settings = self._file.clipboard
        defaults = type(history)
        history.persist = settings.persist is not False
        history.max_items = settings.max_items or defaults.max_items
        history.max_data_size = settings.max_data_size or defaults.max_data_size
        history.trim()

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
            return _release(keymap, key.vk)
        layer = self._active_layer(key.mod)
        if layer is None:
            return None
        user = key.mod & MODKEY_USER_ALL
        held = key.mod & ~MODKEY_USER_ALL
        action = keymap._unified_keytable.get(KeyCondition(key.vk, user))
        if action is not None:
            return add_modifiers(action, held) if isinstance(action, str) else action
        if layer.blocks_unlisted and key.vk not in keymap._vk_mod_map:
            return blocking(keymap, key.vk)
        return None

    def before_tap(self, keymap: "Keymap", key: KeyCondition) -> None:
        """Release a modifier that was tapped alone, before its tap is done.

        The engine does the tap before Windows gets the release: a key sent would
        come with the modifier. Alt and Win also open a menu when they are pressed
        and released with nothing in between, so a tap of Ctrl goes there.

        Args:
            keymap: The engine.
            key: The key, with the modifiers still held.
        """
        is_down = keymap._hook.is_pressed(key.vk)
        if key not in keymap._unified_keytable or not is_down:
            return
        with keymap.get_input_context() as context:
            if key.vk in _MENU_KEYS and not key.mod & ~MODKEY_USER_ALL:
                context.send_key_by_vk(WIN_VK["LCONTROL"], down=True)
                context.send_key_by_vk(WIN_VK["LCONTROL"], down=False)
            context.send_key_by_vk(key.vk, down=False)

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


class _KeyTables:
    """Defines the key tables of one file."""

    def __init__(self, keymap: "Keymap", file: KeymapFile) -> None:
        """Assign a modifier to each key that holds a layer.

        Args:
            keymap: The engine, with no assignments yet.
            file: What to define.
        """
        # Not at the top: Keyhac's actions import the engine, which imports this.
        from keyrein.engine_actions import ActionFactory

        self._keymap = keymap
        self._file = file
        self._factory = ActionFactory(keymap, file.snippets, file.tools, self._key)
        self._stand_ins = {
            code: _STAND_INS[code]
            for layer in file.layers
            for code in map(_code, layer.holders)
            if code in _STAND_INS
        }
        self._modifiers = {
            layer.name: f"User{index}" for index, layer in enumerate(file.layers)
        }
        #: By layer: the modifier of each key that holds it, by its code.
        self._holders = {
            layer.name: dict(
                zip(
                    (self._key(key)[1] for key in layer.holders),
                    (f"{side}{self._modifiers[layer.name]}" for side in "LR"),
                    strict=False,
                )
            )
            for layer in file.layers
        }

    def define(self) -> None:
        """Define all of them, the strongest last."""
        file = self._file
        for code, other in self._stand_ins.items():
            self._keymap.replace_key(code, other)
        for key, other in file.replacements.items():
            self._keymap.replace_key(_code(key), self._key(other)[1])
        for holders in self._holders.values():
            for code, modifier in holders.items():
                self._keymap.define_modifier(code, modifier)
        table = self._table("keys", _ANYWHERE)
        self._assign(table, file.assignments, file.taps)
        for layer in file.layers:
            self._assign_layer(table, layer.name, layer.assignments)
        for app in file.apps:
            table = self._table("apps", app.conditions)
            self._assign(table, app.assignments, app.taps)
            for name, assignments in app.layers.items():
                self._assign_layer(table, name, assignments)

    def _table(self, name: str, conditions: dict[str, Any]) -> KeyTable:
        """Add an empty key table.

        Args:
            name: Its name in the engine's reports.
            conditions: In which windows it is in effect.

        Returns:
            The table.
        """
        return self._keymap.define_keytable(name=name, **conditions)

    def _key(self, expression: str) -> tuple[str, int]:
        """Name a key as the engine sees it.

        Args:
            expression: The key as written.

        Returns:
            The key expression and its virtual key code, with the stand-in of a
            Windows key that holds a layer.
        """
        code = _code(expression)
        if code not in self._stand_ins:
            return expression, code
        other = self._stand_ins[code]
        *modifiers, _name = expression.split("-")
        return "-".join([*modifiers, f"({other})"]), other

    def _assign(
        self, table: KeyTable, assignments: list[Assignment], taps: list[Assignment]
    ) -> None:
        """Fill in what keys do outside the layers.

        Args:
            table: The table.
            assignments: What they do when pressed.
            taps: What they do when tapped alone.
        """
        for prefix, items in (("", assignments), ("O-", taps)):
            for item in items:
                key, code = self._key(item.key)
                table[prefix + key] = self._factory.make(item.action, code, item.key)

    def _assign_layer(
        self, table: KeyTable, name: str, assignments: list[Assignment]
    ) -> None:
        """Fill in what keys do in a layer.

        Args:
            table: The table.
            name: The name of the layer.
            assignments: What they do.
        """
        for item in assignments:
            key, code = self._key(item.key)
            # A holder assigned in its own layer works while the other one is held.
            others = [
                modifier
                for holder, modifier in self._holders[name].items()
                if code in self._holders[name] and holder != code
            ]
            held = others[0] if others else self._modifiers[name]
            table[f"{held}-{key}"] = self._factory.make(
                item.action, code, f"{name}: {item.key}"
            )


def _on_both_sides(modifier: int) -> int:
    """Name the bits the engine sets while a user modifier is held.

    Args:
        modifier: The bit that stands for either side.

    Returns:
        The bits of the left and the right side.
    """
    left = modifier << MODKEY_PLANE_BITS
    return left | left << MODKEY_PLANE_BITS


def _code(key: str) -> int:
    """Look up the code of a key, whatever modifiers are before it.

    Args:
        key: The key expression.

    Returns:
        The virtual key code.
    """
    return parse_key(key).vk


def _do_nothing() -> None:
    """Take the key, and send nothing."""


def _release(keymap: "Keymap", code: int) -> Callable[[], None] | None:
    """Answer for the release of a key: a blocked one is kept back as well.

    Windows is asked too. A key it takes for held was let through at some point,
    before a repeat of it was blocked or while the hook was off, and would stay
    held in the application without its release.

    Args:
        keymap: The engine.
        code: The virtual key code of the key.

    Returns:
        What to do, or None to leave the release alone.
    """
    if code not in keymap.blocked_keys:
        return None
    keymap.blocked_keys.remove(code)
    return None if keymap._hook.is_pressed(code) else _do_nothing


def blocking(keymap: "Keymap", code: int) -> Callable[[], None]:
    """Make the action that keeps a key from the application.

    Args:
        keymap: The engine.
        code: The virtual key code of the key.

    Returns:
        The action, for the press; `YamlConfig.layer_action` takes the release.
    """

    def block() -> None:
        """Take the press."""
        keymap.blocked_keys.add(code)

    return block
