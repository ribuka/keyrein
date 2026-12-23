"""Puts a key assignment file into effect in Keyhac's engine.

A layer is one of the engine's user modifiers, which no application sees. The
keys written in the file go into a key table. What a layer does with the other
combinations of keys and modifiers is decided when one is pressed: a table of
all of them would hold more than a thousand per layer.
"""

import datetime
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from desktop_io.const import (
    MODKEY_PLANE_BITS,
    MODKEY_USER0,
    MODKEY_USER_ALL,
)
from desktop_io.key import KeyCondition, KeyTable
from keyhac.core import permissions
from keyrein.key_expressions import add_modifiers, parse_key
from keyrein.keymap_file import (
    Action,
    Block,
    Date,
    Keystroke,
    Layer,
    Step,
    Text,
    read_keymap_file,
)

if TYPE_CHECKING:
    from keyhac.core.keymap import Keymap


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
        path = Path(config_path)
        if not path.exists():
            permissions.ensure_private_dir(str(path.parent))
            permissions.copy_private(template_path, config_path)
        self._file = read_keymap_file(path)

    def call(self, _name: str, keymap: "Keymap") -> None:
        """Set up the engine.

        Args:
            _name: The function the engine calls in a Python configuration.
            keymap: The engine, with no assignments yet.
        """
        table = keymap.define_keytable(name="keys", focus_path_pattern="*")
        for assignment in self._file.assignments:
            table[assignment.key] = _bound(keymap, assignment.action)
        for tap in self._file.taps:
            table[f"O-{tap.key}"] = _bound(keymap, tap.action)
        for index, layer in enumerate(self._file.layers):
            self._define_layer(keymap, layer, f"User{index}")
        self._set_clipboard_history(keymap)

    def _define_layer(self, keymap: "Keymap", layer: Layer, modifier: str) -> None:
        """Give a layer its modifier and its assignments.

        Args:
            keymap: The engine.
            layer: The layer.
            modifier: The user modifier that stands for it.
        """
        sides = dict(zip(layer.holders, (f"L{modifier}", f"R{modifier}"), strict=False))
        for key, side in sides.items():
            keymap.define_modifier(_code(key), side)
        # A holder assigned in its own layer works while the other one is held.
        others = {
            _code(key): other
            for key in sides
            for holder, other in sides.items()
            if holder != key
        }
        table: KeyTable = keymap.define_keytable(
            name=layer.name, focus_path_pattern="*"
        )
        for assignment in layer.assignments:
            held = others.get(_code(assignment.key), modifier)
            table[f"{held}-{assignment.key}"] = _bound(keymap, assignment.action)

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

    def layer_action(self, keymap: "Keymap", key: KeyCondition) -> object | None:
        """Answer for a key that no assignment matches as it was pressed.

        Args:
            keymap: The engine.
            key: The key, with the modifiers held.

        Returns:
            What to do as a value of a key table, or None to leave the key alone.
        """
        layer = self._active_layer(key.mod)
        if layer is None or key.oneshot or not key.down:
            return None
        user = key.mod & MODKEY_USER_ALL
        held = key.mod & ~MODKEY_USER_ALL
        action = keymap._unified_keytable.get(KeyCondition(key.vk, user))
        if action is not None:
            return add_modifiers(action, held) if isinstance(action, str) else action
        if layer.blocks_unlisted and key.vk not in keymap._vk_mod_map:
            return _do_nothing
        return None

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


def _now() -> datetime.datetime:
    """Tell the time.

    Returns:
        The local time.
    """
    return datetime.datetime.now()


def _do_nothing() -> None:
    """Take the key, and send nothing."""


def _bound(keymap: "Keymap", action: Action) -> str | Callable[[], None]:
    """Turn an action into a value of a key table.

    Args:
        keymap: The engine that will run it.
        action: The action.

    Returns:
        A key expression, or a function.
    """
    if isinstance(action, Keystroke):
        return action.key
    if isinstance(action, Block):
        return _do_nothing
    return _Send(keymap, action.steps)


class _Send:
    """Sends keys and text in one go."""

    def __init__(self, keymap: "Keymap", steps: tuple[Step, ...]) -> None:
        """Keep what to send.

        Args:
            keymap: The engine that sends it.
            steps: What to send, in order.
        """
        self._keymap = keymap
        self._steps = steps

    def __repr__(self) -> str:
        """Describe it for the log.

        Returns:
            The kinds of the steps. Not the text, which can be private.
        """
        return f"Send({', '.join(type(step).__name__ for step in self._steps)})"

    def __call__(self) -> None:
        """Send all of it."""
        with self._keymap.get_input_context() as context:
            for step in self._steps:
                if isinstance(step, Keystroke):
                    context.send_key(step.key)
                elif isinstance(step, Text):
                    context.send_text(step.text)
                elif isinstance(step, Date):
                    context.send_text(_now().strftime(step.format))
