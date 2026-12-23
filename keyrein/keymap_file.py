"""The key assignment file: its format, and the check of a whole file.

What the engine does with it is in ``yaml_config``. How to write one is in
``docs/keymap.md``, and why it looks this way in ``docs/spec/keymap.md``.
"""

import datetime
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from desktop_io.key import KeyCondition
from desktop_io.vk import WIN_VK
from keyrein.key_expressions import parse_key
from keyrein.yaml_nodes import NodeReader, Problem, YamlSyntaxError, line_of, parse

#: The engine has this many modifiers that no application sees.
MAX_LAYERS = 4
#: The engine tells the keys that hold a layer apart as a left and a right one.
MAX_HOLDERS = 2

_WINDOWS_KEYS = (WIN_VK["LWIN"], WIN_VK["RWIN"])
_IME_KEYS = {"on": "Kana", "off": "Eisu"}
_BLOCK = "block"
_STEP_KINDS = ("text", "date", "ime")
_HOLD_KINDS = ("tap", "hold")


@dataclass(frozen=True)
class Keystroke:
    """Sends a key.

    Attributes:
        key: The key expression.
    """

    key: str


@dataclass(frozen=True)
class Text:
    """Types text as it is.

    Attributes:
        text: The text.
    """

    text: str


@dataclass(frozen=True)
class Date:
    """Types the date and time of the key press.

    Attributes:
        format: A ``strftime`` format.
    """

    format: str


Step = Keystroke | Text | Date


@dataclass(frozen=True)
class Steps:
    """Does several things in order.

    Attributes:
        steps: What to do.
    """

    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Block:
    """Keeps the key from the application."""


#: A key on its own is not a ``Steps``: in a layer it takes held modifiers along.
Action = Keystroke | Steps | Block


@dataclass(frozen=True)
class Assignment:
    """What one key does.

    Attributes:
        key: The key expression as written.
        action: What it does.
    """

    key: str
    action: Action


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
    """The clipboard history settings; None for those not written.

    Attributes:
        persist: Whether the history is kept on disk.
        max_items: How many entries it keeps.
        max_data_size: The largest item it takes, in bytes.
    """

    persist: bool | None = None
    max_items: int | None = None
    max_data_size: int | None = None


@dataclass
class KeymapFile:
    """A key assignment file without mistakes.

    Attributes:
        assignments: What keys do outside the layers.
        taps: What the keys that hold a layer do when tapped alone.
        layers: The layers in the order of the file.
        clipboard: The clipboard history settings.
    """

    assignments: list[Assignment] = field(default_factory=list)
    taps: list[Assignment] = field(default_factory=list)
    layers: list[Layer] = field(default_factory=list)
    clipboard: ClipboardSettings = ClipboardSettings()


class KeymapFileError(Exception):
    """A key assignment file has mistakes, and nothing of it is used.

    The text lists all of them, for the user.
    """

    def __init__(self, path: Path, problems: Sequence[Problem]) -> None:
        """Put the mistakes in the order of the file.

        Args:
            path: The file.
            problems: Its mistakes.
        """
        lines = [
            f"  line {problem.line}: {problem.message}" for problem in sorted(problems)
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
    try:
        root = parse(path.read_bytes())
    except YamlSyntaxError as error:
        raise KeymapFileError(path, [error.problem]) from error
    reader = _KeymapReader()
    result = reader.read(root) if root is not None else KeymapFile()
    if reader.problems:
        raise KeymapFileError(path, reader.problems)
    return result


class _KeymapReader(NodeReader):
    """Turns the nodes of one file into a `KeymapFile`."""

    def __init__(self) -> None:
        """Start with an empty result."""
        super().__init__()
        self._result = KeymapFile()
        self._layer_keys: list[tuple[Layer, ScalarNode]] = []

    def read(self, root: Node) -> KeymapFile:
        """Read the whole file.

        Args:
            root: The root node.

        Returns:
            The result, to be used only when no problem was reported.
        """
        sections = {
            # The layers first: the keys refer to them.
            "layers": self._read_layers,
            "keys": self._read_keys,
            "clipboard_history": self._read_clipboard_history,
        }
        found = self.fields(root, "the file", sections)
        for name, read in sections.items():
            if name in found:
                read(found[name][1])
        self._check_holders_inside()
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
        what = f"layer {name}"
        found = self.fields(node, what, ("keys", "unlisted"))
        if "unlisted" in found:
            value = found["unlisted"][1]
            unlisted = self.text(value, "unlisted")
            if unlisted not in (None, _BLOCK, "pass"):
                self.report(value, f"unlisted must be block or pass: {unlisted}")
            layer.blocks_unlisted = unlisted == _BLOCK
        if "keys" in found:
            for key, condition, value in self._keys(found["keys"][1], f"keys of {what}"):
                if self._is_hold(value):
                    self.report(value, "tap and hold can only be in the top-level keys")
                else:
                    self._assign(layer.assignments, key, value)
                if condition is not None:
                    self._layer_keys.append((layer, key))
        elif isinstance(node, MappingNode):
            self.report(node, f"{what} has no keys")
        return layer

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

    # -- keys --------------------------------------------------------------

    def _read_keys(self, node: Node) -> None:
        """Read the top-level ``keys`` section.

        Args:
            node: Its value.
        """
        for key, condition, value in self._keys(node, "keys"):
            if self._is_hold(value):
                self._read_hold(key, condition, value)
            else:
                self._assign(self._result.assignments, key, value)

    def _keys(
        self, node: Node, what: str
    ) -> list[tuple[ScalarNode, KeyCondition | None, Node]]:
        """Read a list of assignments, each to a key of its own.

        Args:
            node: The list.
            what: What it is, for the message.

        Returns:
            The node of each key, the key it names, and the node of its value. A
            wrong key names None; its value is still to be checked.
        """
        lines: dict[KeyCondition, int] = {}
        found = []
        for key, value in self.items(node, what):
            condition = self._condition(key)
            if condition is not None and condition in lines:
                line = lines[condition]
                self.report(key, f"{key.value} is already assigned on line {line}")
            elif condition is not None:
                lines[condition] = line_of(key)
            found.append((key, condition, value))
        return found

    def _assign(
        self, assignments: list[Assignment], key: ScalarNode, value: Node
    ) -> None:
        """Read the action of a key.

        Args:
            assignments: Where to add it.
            key: The key.
            value: The action.
        """
        action = self._action(value)
        if action is not None:
            assignments.append(Assignment(key.value, action))

    def _condition(self, key: ScalarNode) -> KeyCondition | None:
        """Read a key expression.

        Args:
            key: The node.

        Returns:
            The key, or None when it is wrong.
        """
        try:
            return parse_key(key.value)
        except ValueError as error:
            self.report(key, str(error))
            return None

    @staticmethod
    def _is_hold(node: Node) -> bool:
        """Say whether a value gives a key a second role.

        Args:
            node: The value of a key.

        Returns:
            Whether it has a ``tap`` or a ``hold``.
        """
        return isinstance(node, MappingNode) and any(
            name.value in _HOLD_KINDS
            for name, _value in node.value
            if isinstance(name, ScalarNode)
        )

    def _read_hold(
        self, key: ScalarNode, condition: KeyCondition | None, node: Node
    ) -> None:
        """Read a key that holds a layer.

        Args:
            key: The key.
            condition: The key it names; None when it is wrong.
            node: Its ``tap`` and ``hold``.
        """
        if condition is not None and condition.mod:
            self.report(key, "a key with modifiers cannot have a tap or a hold")
        elif condition is not None and condition.vk in _WINDOWS_KEYS:
            self.report(key, "a Windows key cannot hold a layer")
        found = self.fields(node, f"tap and hold of {key.value}", _HOLD_KINDS)
        if "tap" in found:
            self._read_tap(key, found["tap"][1])
        if "hold" not in found:
            self.report(node, "tap needs a hold beside it")
            return
        layer = self._held_layer(found["hold"][1])
        if layer is None or condition is None:
            return
        if len(layer.holders) == MAX_HOLDERS:
            self.report(key, f"only {MAX_HOLDERS} keys can hold a layer: {layer.name}")
        layer.holders.append(key.value)

    def _read_tap(self, key: ScalarNode, node: Node) -> None:
        """Read what a key does when it is tapped alone.

        Args:
            key: The key.
            node: The action.
        """
        action = self._action(node)
        if isinstance(action, Block):
            self.report(node, "tap cannot be block; leave it out")
        elif action is not None:
            self._result.taps.append(Assignment(key.value, action))

    def _held_layer(self, node: Node) -> Layer | None:
        """Read which layer a ``hold`` names.

        Args:
            node: The value of ``hold``.

        Returns:
            The layer, or None when there is none.
        """
        found = self.fields(node, "hold", ("layer",))
        if "layer" not in found:
            if isinstance(node, MappingNode):
                self.report(node, "hold needs a layer")
            return None
        value = found["layer"][1]
        name = self.text(value, "layer")
        layers = {layer.name: layer for layer in self._result.layers}
        if name is not None and name not in layers:
            self.report(value, f"unknown layer: {name}")
        return layers.get(name or "")

    # -- actions -----------------------------------------------------------

    def _action(self, node: Node) -> Action | None:
        """Read what a key does.

        Args:
            node: The value of a key.

        Returns:
            The action, or None when it is wrong.
        """
        if isinstance(node, ScalarNode):
            return Block() if node.value == _BLOCK else self._keystroke(node)
        if not isinstance(node, SequenceNode):
            step = self._step(node)
            return Steps((step,)) if step is not None else None
        if not node.value:
            self.report(node, "the list is empty")
            return None
        steps = [self._step(item) for item in node.value]
        good = tuple(step for step in steps if step is not None)
        return Steps(good) if len(good) == len(steps) else None

    def _step(self, node: Node) -> Step | None:
        """Read one thing to send.

        Args:
            node: A key, or one of ``text``, ``date`` and ``ime``.

        Returns:
            The step, or None when it is wrong.
        """
        if isinstance(node, ScalarNode):
            if node.value == _BLOCK:
                self.report(node, "block cannot be in a list")
                return None
            return self._keystroke(node)
        if isinstance(node, SequenceNode):
            self.report(node, "a list cannot be in a list")
            return None
        readers = {
            "text": lambda text, _node: Text(text),
            "date": self._date,
            "ime": self._ime,
        }
        found = self.fields(node, "an action", _STEP_KINDS)
        if len(found) != 1:
            # An unknown item was reported already.
            if found or not node.value:
                self.report(node, f"an action is one of {', '.join(_STEP_KINDS)}")
            return None
        ((kind, (_name, value)),) = found.items()
        text = self.text(value, kind)
        return readers[kind](text, value) if text is not None else None

    def _keystroke(self, node: ScalarNode) -> Keystroke | None:
        """Read a key to send.

        Args:
            node: The key.

        Returns:
            The step, or None when it is wrong.
        """
        if self.text(node, "an action") is None or self._condition(node) is None:
            return None
        return Keystroke(node.value)

    def _date(self, text: str, node: Node) -> Date | None:
        """Check a date format by using it.

        Args:
            text: The format.
            node: Where it is written.

        Returns:
            The step, or None when Python refuses the format.
        """
        try:
            datetime.datetime.now().strftime(text)
        except ValueError:
            self.report(node, f"not a strftime format: {text}")
            return None
        return Date(text)

    def _ime(self, text: str, node: Node) -> Keystroke | None:
        """Read the state to put the IME in.

        Args:
            text: The state.
            node: Where it is written.

        Returns:
            The step, or None when there is no such state.
        """
        if text not in _IME_KEYS:
            self.report(node, f"ime must be on or off: {text}")
            return None
        return Keystroke(_IME_KEYS[text])

    # -- clipboard_history -------------------------------------------------

    def _read_clipboard_history(self, node: Node) -> None:
        """Read the ``clipboard_history`` section.

        Args:
            node: Its value.
        """
        known = ("persist", "max_items", "max_data_size")
        found = {
            name: value
            for name, (_name, value) in self.fields(
                node, "clipboard_history", known
            ).items()
        }
        self._result.clipboard = ClipboardSettings(
            persist=self._switch(found.get("persist"), "persist"),
            max_items=self._count(found.get("max_items"), "max_items"),
            max_data_size=self._count(found.get("max_data_size"), "max_data_size"),
        )

    def _switch(self, node: Node | None, what: str) -> bool | None:
        """Read ``true`` or ``false``.

        Args:
            node: The value; None when it is not written.
            what: What it is, for the message.

        Returns:
            The value, or None when it is wrong or not written.
        """
        text = self.text(node, what) if node is not None else None
        if node is None or text is None:
            return None
        if text not in ("true", "false"):
            self.report(node, f"{what} must be true or false: {text}")
        return text == "true"

    def _count(self, node: Node | None, what: str) -> int | None:
        """Read a whole number above zero.

        Args:
            node: The value; None when it is not written.
            what: What it is, for the message.

        Returns:
            The number, or None when it is wrong or not written.
        """
        text = self.text(node, what) if node is not None else None
        if node is None or text is None:
            return None
        if not (text.isascii() and text.isdigit() and int(text) > 0):
            self.report(node, f"{what} must be a whole number above 0: {text}")
            return None
        return int(text)
