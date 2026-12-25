"""Puts the assignments of a key assignment file into the engine's key tables.

A layer is one of the engine's user modifiers, which no application sees.
"""

from typing import TYPE_CHECKING, Any

from desktop_io.focus import FocusCondition
from desktop_io.key import KeyTable
from desktop_io.vk import WIN_VK
from keyrein.engine_actions import ActionFactory
from keyrein.key_expressions import parse_key
from keyrein.keymap_actions import Assignment
from keyrein.keymap_file import KeymapFile
from keyrein.overlap import UNASSIGNED
from keyrein.timed_tap import timed

if TYPE_CHECKING:
    from keyhac.core.keymap import Keymap

#: The engine takes no Windows key as a user modifier, so one that holds a layer is
#: replaced by a key code that no keyboard sends (as Keyhac's default configuration
#: does it).
_STAND_INS = {WIN_VK["LWIN"]: 235, WIN_VK["RWIN"]: 218}


class KeyTables:
    """Defines the key tables of one file."""

    def __init__(self, keymap: "Keymap", file: KeymapFile) -> None:
        """Assign a modifier to each key that holds a layer.

        Args:
            keymap: The engine, with no assignments yet.
            file: What to define.
        """
        self._keymap = keymap
        self._file = file
        self._factory = ActionFactory(keymap, file, self._key)
        self._stand_ins = {
            code: _STAND_INS[code]
            for layer in file.layers
            for code in map(_code, layer.holders)
            if code in _STAND_INS
        }
        self._modifiers = {
            layer.name: f"User{index}" for index, layer in enumerate(file.layers)
        }
        taps = [*file.taps, *(tap for app in file.apps for tap in app.taps)]
        self._tapped = {_code(tap.key) for tap in taps}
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

    @property
    def waiting(self) -> frozenset[int]:
        """The keys that hold a layer only once it is clear that they are not tapped.

        By their codes, after a replacement.
        """
        return frozenset(self._key(key)[1] for key in self._file.waiting)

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
        table = self._table_for_all()
        self._assign(table, file.assignments, file.taps)
        for layer in file.layers:
            self._assign_layer(table, layer.name, layer.assignments)
        for app in file.apps:
            table = self._table("apps", app.conditions)
            self._assign(table, app.assignments, app.taps)
            for name, assignments in app.layers.items():
                self._assign_layer(table, name, assignments)
        # The engine does so when the focus changes, which it does not when the first
        # key comes while no window has it.
        self._keymap._update_unified_keytable()

    def _table_for_all(self) -> KeyTable:
        """Add the key table that is always in effect.

        Returns:
            The table. Not made with the pattern ``*``: that holds only while a
            window has the focus.
        """
        table = self._keymap.define_keytable(name="keys")
        self._keymap._keytable_list.append((FocusCondition(), table))
        return table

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
        # A key pressed and a key tapped alone are two keys to the engine. In the
        # file they are one, so what a stronger table says of either replaces both.
        for item in assignments:
            key, code = self._key(item.key)
            table[key] = self._factory.make(item.action, code, item.key)
            if _code(item.key) in self._tapped:
                table[f"O-{key}"] = UNASSIGNED
        for item in taps:
            key, code = self._key(item.key)
            action = self._factory.make(item.action, code, item.key)
            if item.tapping_term is not None:
                action = timed(action, item.tapping_term)
            table[key] = UNASSIGNED
            table[f"O-{key}"] = action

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


def _code(key: str) -> int:
    """Look up the code of a key, whatever modifiers are before it.

    Args:
        key: The key expression.

    Returns:
        The virtual key code.
    """
    return parse_key(key).vk
