"""Puts a key assignment file into effect in Keyhac's engine.

A layer is one of the engine's user modifiers, which no application sees. The
keys written in the file go into a key table. What a layer does with the other
combinations of keys and modifiers is decided when one is pressed: a table of
all of them would hold more than a thousand per layer.
"""

import contextlib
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
    Assignment,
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
        table = keymap.define_keytable(name="keys", focus_path_pattern="*")
        for assignment in self._file.assignments:
            table[assignment.key] = self._bound(keymap, assignment)
        for tap in self._file.taps:
            table[f"O-{tap.key}"] = self._bound(keymap, tap)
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
            table[f"{held}-{assignment.key}"] = self._bound(keymap, assignment)

    @staticmethod
    def _bound(
        keymap: "Keymap", assignment: Assignment
    ) -> str | Callable[[], None]:
        """Turn what a key does into a value of a key table.

        Args:
            keymap: The engine that will run it.
            assignment: The key and its action.

        Returns:
            A key expression, or a function.
        """
        action = assignment.action
        if isinstance(action, Keystroke):
            return action.key
        if isinstance(action, Block):
            return _blocking(keymap, _code(assignment.key))
        return _Send(keymap, action.steps)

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
            return _blocking(keymap, key.vk)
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


def _blocking(keymap: "Keymap", code: int) -> Callable[[], None]:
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
