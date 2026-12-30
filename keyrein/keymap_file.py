"""The key assignment file: its sections, and the check of a whole file.

What the engine does with it is in ``yaml_config``. How to write one is in
``docs/keymap.md``, and why it looks this way in ``docs/spec/keymap.md``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from yaml.nodes import MappingNode, Node, ScalarNode

from desktop_io.key import KeyCondition
from desktop_io.vk import WIN_VK
from keyrein.key_expressions import parse_key
from keyrein.keymap_actions import (
    DOUBLE_TAP,
    Action,
    ActionReader,
    Assignment,
    Block,
    Date,
    DoubleTap,
    Text,
    has_item,
)
from keyrein.yaml_nodes import Problem, YamlSyntaxError, line_of, parse

#: The engine has this many modifiers that no application sees.
MAX_LAYERS = 4
#: The engine tells the keys that hold a layer apart as a left and a right one.
MAX_HOLDERS = 2

#: How long a key can be held and still count as tapped, in milliseconds, when the
#: file does not say. QMK and ZMK have the same default.
DEFAULT_TAPPING_TERM = 200
#: The longest that can be written.
MAX_TAPPING_TERM = 10000

#: The time between the items of a list when the file does not say, in milliseconds.
#: The Notepad of Windows 11 loses keys that come faster.
DEFAULT_DELAY_BETWEEN_KEYS = 30
#: The longest that can be written.
MAX_DELAY_BETWEEN_KEYS = 1000

#: The clipboard tools there are.
TOOLS = ("quote", "unindent", "upper_case", "half_width", "full_width")

#: The lists that take what they show from the clipboard history.
_NEED_HISTORY = ("clipboard_history", "clipboard_tools")

_MODIFIER_KEYS = tuple(
    WIN_VK[side + name]
    for name in ("SHIFT", "CONTROL", "MENU", "WIN")
    for side in ("L", "R")
)
_WINDOWS_KEYS = (WIN_VK["LWIN"], WIN_VK["RWIN"])
_BLOCK = "block"
_HOLD_ITEMS = ("tap", "hold")
_TAPPING_TERM = "tapping_term"
_IMMEDIATELY = "immediately"
#: What ``immediately`` was called, beside ``hold``, up to 0.0.7. Only for the message.
_HOLD_IMMEDIATELY = "hold_immediately"
#: The conditions of ``apps``, with what `Keymap.define_keytable` calls them.
_CONDITIONS = {
    "app": "app",
    "title": "title",
    "class_name": "class_name",
    "focus_path": "focus_path_pattern",
}


@dataclass
class Layer:
    """Assignments in effect while a key is held.

    Attributes:
        name: Its name.
        assignments: What the keys do in it.
        blocks_unlisted: Whether the other keys do nothing.
        holders: The keys that hold it.
    """

    name: str
    assignments: list[Assignment] = field(default_factory=list)
    blocks_unlisted: bool = False
    holders: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ClipboardSettings:
    """The clipboard history settings.

    Attributes:
        persist: Whether the history is kept on disk.
        max_items: How many entries it keeps; 0 when it is off.
        max_data_size: The largest item it takes, in bytes; None when not written.
    """

    persist: bool = False
    max_items: int = 0
    max_data_size: int | None = None


@dataclass(frozen=True)
class Snippet:
    """Text to choose from a list.

    Attributes:
        icon: What to show before it.
        label: What to show for it.
        content: What to paste.
    """

    icon: str
    label: str
    content: Text | Date


@dataclass
class AppKeys:
    """Assignments in effect in some windows only.

    Attributes:
        conditions: Which windows, as arguments of `Keymap.define_keytable`.
        assignments: What keys do outside the layers.
        taps: What modifiers do when tapped alone.
        layers: What keys do in a layer, by its name.
    """

    conditions: dict[str, str]
    assignments: list[Assignment] = field(default_factory=list)
    taps: list[Assignment] = field(default_factory=list)
    layers: dict[str, list[Assignment]] = field(default_factory=dict)


@dataclass
class KeymapFile:
    """A key assignment file without mistakes.

    Attributes:
        replacements: The keys taken for another key, with that one.
        assignments: What keys do outside the layers.
        taps: What modifiers, and the keys that hold a layer, do when tapped alone.
        waiting_keys: The keys that hold a layer, but not immediately where they have a
            tap, which can also be one of ``apps``.
        layers: The layers in the order of the file.
        apps: The assignments for some windows, the strongest last.
        snippets: The texts to choose from.
        tools: The clipboard tools to choose from, some of ``TOOLS``.
        clipboard: The clipboard history settings.
        tapping_term: How long a key can be held and still count as tapped, in
            milliseconds, unless its assignment has a time of its own.
        delay_between_keys: The time between the items of a list, in milliseconds.
        repeat_while_held: Whether a list is sent again while its key is held.
        pass_to_remote_desktop: Whether keys go unchanged to a PC shown by Remote
            Desktop.
    """

    replacements: dict[str, str] = field(default_factory=dict)
    assignments: list[Assignment] = field(default_factory=list)
    taps: list[Assignment] = field(default_factory=list)
    waiting_keys: list[str] = field(default_factory=list)
    layers: list[Layer] = field(default_factory=list)
    apps: list[AppKeys] = field(default_factory=list)
    snippets: list[Snippet] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    clipboard: ClipboardSettings = ClipboardSettings()
    tapping_term: int = DEFAULT_TAPPING_TERM
    delay_between_keys: int = DEFAULT_DELAY_BETWEEN_KEYS
    repeat_while_held: bool = True
    pass_to_remote_desktop: bool = True


class KeymapFileError(Exception):
    """A key assignment file has mistakes, and nothing of it is used.

    The text lists all of them, for the user.

    Attributes:
        problems: The mistakes, in the order of the file.
    """

    def __init__(self, path: Path, problems: Sequence[Problem]) -> None:
        """Put the mistakes in the order of the file.

        Args:
            path: The file.
            problems: Its mistakes.
        """
        self.problems = sorted(problems)
        lines = [
            f"  line {problem.line}: {problem.message}" for problem in self.problems
        ]
        super().__init__("\n".join([f"Loading {path.name} failed:", *lines]))


def read_keymap_file(path: Path) -> KeymapFile:
    """Read and check a key assignment file.

    Args:
        path: The file.

    Returns:
        What it says.

    Raises:
        KeymapFileError: When it has mistakes.
        OSError: When it cannot be read.
    """
    return read_keymap(path, path.read_bytes())


def read_keymap(path: Path, content: bytes) -> KeymapFile:
    """Check what was read from a key assignment file.

    Args:
        path: The file, for the message.
        content: What is in it.

    Returns:
        What it says.

    Raises:
        KeymapFileError: When it has mistakes.
    """
    try:
        root = parse(content)
    except YamlSyntaxError as error:
        raise KeymapFileError(path, [error.problem]) from error
    reader = _KeymapReader()
    result = reader.read(root) if root is not None else KeymapFile()
    if reader.problems:
        raise KeymapFileError(path, reader.problems)
    return result


class _KeymapReader(ActionReader):
    """Turns the nodes of one file into a `KeymapFile`."""

    def __init__(self) -> None:
        """Start with an empty result."""
        super().__init__()
        self._result = KeymapFile()
        self._layer_keys: list[tuple[Layer, ScalarNode]] = []
        self._double_tap_keys: list[tuple[KeyCondition, ScalarNode]] = []
        self._replaced: dict[int, int] = {}  # key code: line
        self._listed: set[str] = set()  # the lists with something in them
        self._is_history_wrong = False

    def read(self, root: Node) -> KeymapFile:
        """Read the whole file.

        Args:
            root: The root node.

        Returns:
            The result, to be used only when no problem was reported.
        """
        sections = {
            # What the others refer to comes first.
            "layers": self._read_layers,
            "replace": self._read_replace,
            "keys": self._read_keys,
            "apps": self._read_apps,
            "snippets": self._read_snippets,
            "clipboard_tools": self._read_tools,
            "clipboard_history": self._read_clipboard_history,
            "settings": self._read_settings,
        }
        found = self.fields(root, "the file", sections)
        for name, read in sections.items():
            if name in found:
                read(found[name][1])
        self._check_holders_inside()
        self._check_held_keys()
        self._check_shown()
        return self._result

    # -- layers ------------------------------------------------------------

    def _read_layers(self, node: Node) -> None:
        """Read the ``layers`` section.

        Args:
            node: Its value.
        """
        for index, (name, value) in enumerate(self.fields(node, "layers").values()):
            if index == MAX_LAYERS:
                self.report(name, f"only {MAX_LAYERS} layers can be defined")
            self._result.layers.append(self._layer(name.value, value))

    def _layer(self, name: str, node: Node) -> Layer:
        """Read one layer.

        Args:
            name: Its name.
            node: Its value.

        Returns:
            The layer, without the keys that hold it.
        """
        layer = Layer(name)
        found = self.fields(node, f"layer {name}", ("keys", "unlisted"))
        if "unlisted" in found:
            value = found["unlisted"][1]
            unlisted = self.text(value, "unlisted")
            if unlisted not in (None, _BLOCK, "pass"):
                self.report(value, f"unlisted must be block or pass: {unlisted}")
            layer.blocks_unlisted = unlisted == _BLOCK
        if "keys" in found:
            layer.assignments = self._layer_assignments(layer, found["keys"][1])
        elif isinstance(node, MappingNode):
            self.report(node, f"layer {name} has no keys")
        return layer

    def _layer_assignments(self, layer: Layer, node: Node) -> list[Assignment]:
        """Read what keys do in a layer.

        Args:
            layer: The layer.
            node: The list of assignments.

        Returns:
            The assignments.
        """
        assignments: list[Assignment] = []
        for key, condition, value in self.keys(node, f"keys of layer {layer.name}"):
            if has_item(value, (DOUBLE_TAP,)):
                # Its key is checked with those that hold any layer.
                self._assign_double_tap(assignments, key, condition, value)
                continue
            if has_item(value, _HOLD_ITEMS):
                self.report(value, "tap and hold cannot be in a layer")
            else:
                self._assign(assignments, key, value)
            if condition is not None:
                self._layer_keys.append((layer, key))
        return assignments

    def _check_holders_inside(self) -> None:
        """Report a layer that assigns the only key holding it.

        That key would have to be pressed while it is held.
        """
        for layer, key in self._layer_keys:
            if len(layer.holders) != 1:
                continue
            if parse_key(key.value).vk == parse_key(layer.holders[0]).vk:
                self.report(
                    key, f"{key.value} is the only key that holds layer {layer.name}"
                )

    def _check_held_keys(self) -> None:
        """Report what a key cannot do that is held for a key to come.

        The engine goes on waiting for the second key when one is pressed, and the
        tap alone of a key would be late with a double tap beside it.
        """
        holders = [
            parse_key(key).vk for layer in self._result.layers for key in layer.holders
        ]
        for keys, use in (
            (self.second_keys, "be in then"),
            (self._double_tap_keys, f"have a {DOUBLE_TAP}"),
        ):
            for condition, key in keys:
                if condition.vk in (*_MODIFIER_KEYS, *holders):
                    self.report(
                        key, f"{key.value} is held for other keys, so it cannot {use}"
                    )

    # -- keys --------------------------------------------------------------

    def _read_replace(self, node: Node) -> None:
        """Read the ``replace`` section.

        Args:
            node: Its value.
        """
        for key, condition, value in self.keys(node, "replace"):
            if condition is not None:
                self._replaced[condition.vk] = line_of(key)
            if condition is not None and condition.mod:
                self.report(key, "only a key without modifiers can be replaced")
            if self.text(value, "a key to replace with") is None:
                continue
            assert isinstance(value, ScalarNode)
            other = self.condition(value)
            if other is not None and other.mod:
                self.report(value, "a key can only be replaced with one key")
            self._result.replacements[key.value] = value.value

    def _read_keys(self, node: Node) -> None:
        """Read the top-level ``keys`` section.

        Args:
            node: Its value.
        """
        for key, condition, value in self.keys(node, "keys"):
            if has_item(value, (DOUBLE_TAP,)):
                self._assign_double_tap(
                    self._result.assignments, key, condition, value
                )
            elif has_item(value, _HOLD_ITEMS):
                self._read_tap(self._result.taps, key, condition, value)
                self._read_hold(key, condition, value)
            else:
                self._assign(self._result.assignments, key, value)

    def _assign(
        self, assignments: list[Assignment], key: ScalarNode, value: Node
    ) -> None:
        """Read the action of a key.

        Args:
            assignments: Where to add it.
            key: The key.
            value: The action.
        """
        action = self.action(value)
        if action is not None:
            assignments.append(Assignment(key.value, action))

    def _assign_double_tap(
        self,
        assignments: list[Assignment],
        key: ScalarNode,
        condition: KeyCondition | None,
        node: Node,
    ) -> None:
        """Read what a key does when it is tapped twice, and when only once.

        Args:
            assignments: Where to add it.
            key: The key.
            condition: The key it names; None when it is wrong.
            node: Its ``double_tap`` and ``tap``, and their time.
        """
        what = f"tap and {DOUBLE_TAP} of {key.value}"
        found = self.fields(node, what, (*_HOLD_ITEMS, DOUBLE_TAP, _TAPPING_TERM))
        if "hold" in found:
            self.report(found[DOUBLE_TAP][0], f"{DOUBLE_TAP} cannot be beside hold")
        elif condition is not None:
            self._double_tap_keys.append((condition, key))
        actions = {
            name: self._tap_action(name, found[name][1])
            for name in ("tap", DOUBLE_TAP)
            if name in found
        }
        term = self._own_tapping_term(found)
        double_tap = actions[DOUBLE_TAP]
        if double_tap is not None:
            action = DoubleTap(actions.get("tap"), double_tap, term)
            assignments.append(Assignment(key.value, action))

    def _own_tapping_term(
        self, found: dict[str, tuple[ScalarNode, Node]]
    ) -> int | None:
        """Read the time that is written for one key.

        Args:
            found: What the key is assigned, by name.

        Returns:
            The time in milliseconds, or None when it is left out or wrong.
        """
        if _TAPPING_TERM in found:
            _name, value = found[_TAPPING_TERM]
            is_single = isinstance(value, ScalarNode)
            if not is_single or not value.value:
                # One message for all that is no number, unlike in the settings.
                written = "(empty)" if is_single else "(not a single value)"
                self.report(
                    value, f"{_TAPPING_TERM} must be a whole number above 0: {written}"
                )
                return None
        return self._tapping_term(found)

    def _tap_action(self, name: str, node: Node) -> Action | None:
        """Read what a number of taps does.

        Args:
            name: Its name.
            node: The action.

        Returns:
            The action, or None when it is wrong.
        """
        action = self.action(node)
        if isinstance(action, Block):
            self.report(node, f"{name} cannot be block; leave it out")
            return None
        return action

    def _read_tap(
        self,
        taps: list[Assignment],
        key: ScalarNode,
        condition: KeyCondition | None,
        node: Node,
    ) -> None:
        """Read what a key does when it is tapped alone.

        Args:
            taps: Where to add it.
            key: The key.
            condition: The key it names; None when it is wrong.
            node: Its ``tap`` and ``hold``, and the time of the tap.
        """
        what = f"tap and hold of {key.value}"
        known = (*_HOLD_ITEMS, _TAPPING_TERM, _HOLD_IMMEDIATELY)
        found = self.fields(node, what, known)
        if "tap" in found:
            action = self._tap_action("tap", found["tap"][1])
            term = self._own_tapping_term(found)
            if action is not None:
                taps.append(Assignment(key.value, action, term))
        elif _TAPPING_TERM in found:
            name, _value = found[_TAPPING_TERM]
            self.report(name, f"{_TAPPING_TERM} of {key.value} needs a tap")
        if _HOLD_IMMEDIATELY in found:
            name, value = found[_HOLD_IMMEDIATELY]
            is_off = isinstance(value, ScalarNode) and value.value == "false"
            written = "false" if is_off else "true"
            example = f"hold: {{layer: ..., {_IMMEDIATELY}: {written}}}"
            self.report(name, f"{_HOLD_IMMEDIATELY} has moved into {example}")
        is_modifier = condition is None or condition.vk in _MODIFIER_KEYS
        if "hold" not in found and not is_modifier:
            self.report(node, "only Ctrl, Shift, Alt and Win can have a tap alone")

    def _read_hold(
        self, key: ScalarNode, condition: KeyCondition | None, node: Node
    ) -> None:
        """Read which layer a key holds, and whether it waits where it can be tapped.

        Args:
            key: The key.
            condition: The key it names; None when it is wrong.
            node: Its ``tap`` and ``hold``, of which the names were checked.
        """
        hold = next((value for name, value in node.value if name.value == "hold"), None)
        if hold is None:
            return
        if condition is not None and condition.mod:
            self.report(key, "a key with modifiers cannot hold a layer")
        # Another key can be swapped with this one, and then holds the layer.
        if (
            condition is not None
            and condition.vk in _WINDOWS_KEYS
            and condition.vk in self._replaced
        ):
            line = self._replaced[condition.vk]
            self.report(key, f"{key.value} is already replaced on line {line}")
        found = self.fields(hold, "hold", ("layer", _IMMEDIATELY))
        if self._waits(key, node, found):
            self._result.waiting_keys.append(key.value)
        layer = self._held_layer(hold, found)
        if layer is None or condition is None:
            return
        if len(layer.holders) == MAX_HOLDERS:
            self.report(key, f"only {MAX_HOLDERS} keys can hold a layer: {layer.name}")
        layer.holders.append(key.value)

    def _waits(
        self, key: ScalarNode, node: Node, found: dict[str, tuple[ScalarNode, Node]]
    ) -> bool:
        """Read whether a key waits where it can be tapped or held.

        Args:
            key: The key.
            node: Its ``tap`` and ``hold``.
            found: What its ``hold`` has, by name.

        Returns:
            Whether it does not hold its layer immediately.
        """
        if _IMMEDIATELY not in found:
            return True
        name, value = found[_IMMEDIATELY]
        if not has_item(node, ("tap",)):
            self.report(name, f"{_IMMEDIATELY} of {key.value} needs a tap")
        return self.switch(value, _IMMEDIATELY) is False

    def _held_layer(
        self, node: Node, found: dict[str, tuple[ScalarNode, Node]]
    ) -> Layer | None:
        """Read which layer a ``hold`` names.

        Args:
            node: The value of ``hold``.
            found: What it has, by name.

        Returns:
            The layer, or None when there is none.
        """
        if "layer" not in found:
            if isinstance(node, MappingNode):
                self.report(node, "hold needs a layer")
            return None
        value = found["layer"][1]
        name = self.text(value, "layer")
        return self._defined_layer(value, name) if name is not None else None

    def _defined_layer(self, node: Node, name: str) -> Layer | None:
        """Look up a layer.

        Args:
            node: Where its name is written.
            name: The name.

        Returns:
            The layer, or None when there is none of that name.
        """
        for layer in self._result.layers:
            if layer.name == name:
                return layer
        self.report(node, f"unknown layer: {name}")
        return None

    # -- apps --------------------------------------------------------------

    def _read_apps(self, node: Node) -> None:
        """Read the ``apps`` section.

        Args:
            node: Its value.
        """
        for item in self.sequence(node, "apps"):
            found = {
                name: value
                for name, (_name, value) in self.fields(
                    item, "apps", (*_CONDITIONS, "keys", "layers")
                ).items()
            }
            app = AppKeys(self._conditions(item, found))
            if "keys" in found:
                self._read_app_keys(app, found["keys"])
            if "layers" in found:
                self._read_app_layers(app, found["layers"])
            if isinstance(item, MappingNode) and not {"keys", "layers"} & {*found}:
                self.report(item, "an item of apps needs keys or layers")
            self._result.apps.append(app)

    def _conditions(self, node: Node, found: dict[str, Node]) -> dict[str, str]:
        """Read which windows an item of ``apps`` is for.

        Args:
            node: The item.
            found: What it has, by name.

        Returns:
            The arguments for `Keymap.define_keytable`.
        """
        written = [name for name in _CONDITIONS if name in found]
        if isinstance(node, MappingNode) and not written:
            names = ", ".join(_CONDITIONS)
            self.report(node, f"an item of apps needs one of {names}")
        texts = {_CONDITIONS[name]: self.text(found[name], name) for name in written}
        return {name: text for name, text in texts.items() if text is not None}

    def _read_app_keys(self, app: AppKeys, node: Node) -> None:
        """Read what keys do in some windows.

        Args:
            app: Where to add it.
            node: The list of assignments.
        """
        for key, condition, value in self.keys(node, "keys of apps"):
            if has_item(value, (DOUBLE_TAP,)):
                self._assign_double_tap(app.assignments, key, condition, value)
            elif has_item(value, ("hold",)):
                self.report(value, "hold can only be in the top-level keys")
            elif has_item(value, _HOLD_ITEMS):
                self._read_tap(app.taps, key, condition, value)
            else:
                self._assign(app.assignments, key, value)

    def _read_app_layers(self, app: AppKeys, node: Node) -> None:
        """Read what keys do in the layers in some windows.

        Args:
            app: Where to add it.
            node: The layers.
        """
        for name, value in self.fields(node, "layers of apps").values():
            layer = self._defined_layer(name, name.value)
            found = self.fields(value, f"layer {name.value} of apps", ("keys",))
            if "keys" in found:
                app.layers[name.value] = self._layer_assignments(
                    # The keys of a layer that is not there are checked as well.
                    layer or Layer(name.value),
                    found["keys"][1],
                )
            elif isinstance(value, MappingNode) and not value.value:
                self.report(value, f"layer {name.value} of apps has no keys")

    # -- lists to choose from ----------------------------------------------

    def _read_snippets(self, node: Node) -> None:
        """Read the ``snippets`` section.

        Args:
            node: Its value.
        """
        for item in self.sequence(node, "snippets"):
            self._listed.add("snippets")
            found = self.fields(item, "a snippet", ("icon", "label", "text", "date"))
            texts = {
                name: self.text(value, name) for name, (_name, value) in found.items()
            }
            if ("text" in found) == ("date" in found):
                if isinstance(item, MappingNode):
                    self.report(item, "a snippet needs either a text or a date")
                continue
            content = (
                Text(texts["text"] or "")
                if "text" in found
                else self.date(texts["date"] or "", found["date"][1])
            )
            if content is None:
                continue
            label = texts.get("label") or texts.get("text") or texts.get("date") or ""
            self._result.snippets.append(
                Snippet(texts.get("icon") or "", label, content)
            )

    def _read_tools(self, node: Node) -> None:
        """Read the ``clipboard_tools`` section.

        Args:
            node: Its value.
        """
        for item in self.sequence(node, "clipboard_tools"):
            self._listed.add("clipboard_tools")
            name = self.text(item, "a clipboard tool")
            if name is not None and name not in TOOLS:
                self.report(item, f"unknown clipboard tool: {name}")
            elif name is not None:
                self._result.tools.append(name)

    def _check_shown(self) -> None:
        """Report the opening of a list that has nothing in it."""
        # With a mistake in its settings, whether the history is off is not known.
        is_off = not self._is_history_wrong and self._result.clipboard.max_items == 0
        for name, node in self.shown:
            if name in ("snippets", "clipboard_tools") and name not in self._listed:
                self.report(node, f"there are no {name} to show")
            if name in _NEED_HISTORY and is_off:
                self.report(
                    node,
                    f"{name} cannot be shown: the clipboard history is off "
                    "(set its max_items above 0)",
                )

    # -- clipboard_history -------------------------------------------------

    def _read_clipboard_history(self, node: Node) -> None:
        """Read the ``clipboard_history`` section.

        Args:
            node: Its value.
        """
        mistakes = len(self.problems)
        known = ("persist", "max_items", "max_data_size")
        found = {
            name: value
            for name, (_name, value) in self.fields(
                node, "clipboard_history", known
            ).items()
        }
        counts = {
            name: self.count(found[name], name, minimum=minimum)
            for name, minimum in (("max_items", 0), ("max_data_size", 1))
            if name in found
        }
        persist = found.get("persist")
        self._result.clipboard = ClipboardSettings(
            persist=persist is not None and self.switch(persist, "persist") is True,
            max_items=counts.get("max_items") or 0,
            max_data_size=counts.get("max_data_size"),
        )
        self._is_history_wrong = len(self.problems) > mistakes

    # -- settings ----------------------------------------------------------

    def _read_settings(self, node: Node) -> None:
        """Read the ``settings`` section.

        Args:
            node: Its value.
        """
        passing, sequence = "pass_to_remote_desktop", "key_sequence"
        found = self.fields(node, "settings", (_TAPPING_TERM, passing, sequence))
        term = self._tapping_term(found)
        if term is not None:
            self._result.tapping_term = term
        if passing in found:
            is_on = self.switch(found[passing][1], passing)
            self._result.pass_to_remote_desktop = is_on is True
        if sequence in found:
            self._read_key_sequence(sequence, found[sequence][1])

    def _tapping_term(self, found: dict[str, tuple[ScalarNode, Node]]) -> int | None:
        """Read the time of a tap, of one key or of the settings.

        Args:
            found: The items it can be one of, by name.

        Returns:
            The time in milliseconds, or None when it is left out or wrong.
        """
        if _TAPPING_TERM not in found:
            return None
        _name, value = found[_TAPPING_TERM]
        return self.count(value, _TAPPING_TERM, maximum=MAX_TAPPING_TERM)

    def _read_key_sequence(self, name: str, node: Node) -> None:
        """Read how lists are sent.

        Args:
            name: Its name in the file.
            node: Its value.
        """
        delay, repeat = "delay_between_keys", "repeat_while_held"
        found = self.fields(node, name, (delay, repeat))
        if delay in found:
            limit = MAX_DELAY_BETWEEN_KEYS
            value = found[delay][1]
            milliseconds = self.count(value, delay, minimum=0, maximum=limit)
            if milliseconds is not None:
                self._result.delay_between_keys = milliseconds
        if repeat in found:
            is_on = self.switch(found[repeat][1], repeat)
            self._result.repeat_while_held = is_on is True
