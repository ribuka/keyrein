"""What a key can do in a key assignment file, and the check of how it is written.

How the actions are carried out is in ``engine_actions``.
"""

import datetime
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from desktop_io.key import KeyCondition
from keyrein.key_expressions import parse_key
from keyrein.yaml_nodes import NodeReader, line_of

#: The name that makes an assignment a `DoubleTap`.
DOUBLE_TAP = "double_tap"

_BLOCK = "block"
#: Actions that are a single word.
COMMANDS = ("minimize_window", "record_macro", "play_macro", "report_caret")
#: The command that ``{ime: toggle}`` stands for.
TOGGLE_IME = "toggle_ime"

#: The lists that open in a window of their own.
LISTS = ("clipboard_history", "snippets", "clipboard_tools")
#: The lists that can only be put in a page.
PAGE_LISTS = (
    "key_bindings",
    "actions",
    "applications",
    "bookmarks",
    "controls",
    "windows",
    "browser_tabs",
)

#: The keys that put the IME in a state.
IME_KEYS = {"on": "Kana", "off": "Eisu"}
_DIRECTIONS = ("left", "right", "up", "down")
_POSITIONS = ("left", "right", "top", "bottom", "full")
_TO_EDGE = "to_edge"
_DEFAULT_DISTANCE = 10

#: The actions written as ``{name: value}``, each with what can be beside it.
_KINDS: dict[str, tuple[str, ...]] = {
    "text": (),
    "date": (),
    "ime": (),
    "show": (),
    "move_window": ("distance",),
    "snap_window": (),
    "activate_window": (),
    "activate_app": ("launch", "reverse"),
    "then": (),
    "balloon": (),
}
#: The item of a list that is no action.
_WAIT = "wait"
#: The longest that can be written, in milliseconds.
_MAX_WAIT = 10000
#: How many UTF-16 units an action can type. Windows can take the hook out when a key
#: takes longer than about 300 ms: 300 units took up to 249 ms, and 1000 up to 681.
_MAX_TEXT = 300
_ITEMS = (*_KINDS, *(option for options in _KINDS.values() for option in options))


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
    """Types the date and time it is typed at.

    Attributes:
        format: A ``strftime`` format.
    """

    format: str


@dataclass(frozen=True)
class Wait:
    """Lets time pass before the next item of a list.

    Attributes:
        milliseconds: How long.
    """

    milliseconds: int


Step = Keystroke | Text | Date


@dataclass(frozen=True)
class Steps:
    """Does several things in order.

    Attributes:
        steps: What to do, and where to wait. Not only waits.
    """

    steps: tuple[Step | Wait, ...]


@dataclass(frozen=True)
class Block:
    """Keeps the key from the application."""


@dataclass(frozen=True)
class Command:
    """Does something that needs no more than its name.

    Attributes:
        name: One of ``COMMANDS``, or ``TOGGLE_IME``.
    """

    name: str


@dataclass(frozen=True)
class Show:
    """Opens a list in a window.

    Attributes:
        name: One of ``LISTS``.
    """

    name: str


@dataclass(frozen=True)
class ShowPages:
    """Opens a window with several lists, divided into pages.

    Attributes:
        pages: The name of each page, and the names of its lists.
    """

    pages: tuple[tuple[str, tuple[str, ...]], ...]


@dataclass(frozen=True)
class MoveWindow:
    """Moves the window in front.

    Attributes:
        direction: Where to.
        distance: How far in pixels; None for up to the next edge.
    """

    direction: str
    distance: int | None


@dataclass(frozen=True)
class SnapWindow:
    """Fits the window in front into a half of the screen, or all of it.

    Attributes:
        position: Which part.
    """

    position: str


@dataclass(frozen=True)
class ActivateWindow:
    """Brings a window of an application to the front.

    Attributes:
        app: The pattern of its name.
    """

    app: str


@dataclass(frozen=True)
class ActivateApp:
    """Goes to an application, on to its next window, or starts it.

    Attributes:
        app: The pattern of its name.
        launch: What to start when it has no window; None for nothing.
        reverse: Whether to go through its windows the other way.
    """

    app: str
    launch: str | None
    reverse: bool


@dataclass(frozen=True)
class Balloon:
    """Shows text near the text cursor for a moment.

    Attributes:
        text: The text.
    """

    text: str


@dataclass(frozen=True)
class Then:
    """Waits for a second key.

    Attributes:
        assignments: What each second key does.
    """

    assignments: tuple["Assignment", ...]


@dataclass(frozen=True)
class DoubleTap:
    """Does one thing when the key is tapped twice, and another when only once.

    Attributes:
        tap: What one tap does; None for nothing.
        double_tap: What two taps do.
        tapping_term: How long the second press can come after the first, in
            milliseconds; None for the time of the settings.
    """

    tap: "Action | None"
    double_tap: "Action"
    tapping_term: int | None = None


#: A key on its own is not a ``Steps``: in a layer it takes held modifiers along.
Action = (
    Keystroke
    | Steps
    | Block
    | Command
    | Show
    | ShowPages
    | MoveWindow
    | SnapWindow
    | ActivateWindow
    | ActivateApp
    | Balloon
    | Then
    | DoubleTap
)


@dataclass(frozen=True)
class Assignment:
    """What one key does.

    Attributes:
        key: The key expression as written.
        action: What it does.
        tapping_term: For a tap alone: how long the key can be held, in
            milliseconds; None for the time of the settings.
    """

    key: str
    action: Action
    tapping_term: int | None = None


def has_item(node: Node, names: Sequence[str]) -> bool:
    """Say whether a node is a mapping with one of these names in it.

    Args:
        node: The node.
        names: The names.

    Returns:
        Whether it has one, whatever else it has.
    """
    return isinstance(node, MappingNode) and any(
        name.value in names
        for name, _value in node.value
        if isinstance(name, ScalarNode)
    )


def _utf16_length(text: str) -> int:
    """Count what Windows is sent for a text.

    Args:
        text: The text.

    Returns:
        The number of UTF-16 units: two for most emoji.
    """
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


class ActionReader(NodeReader):
    """Reads keys and actions.

    Attributes:
        shown: The lists the actions open, each with where that is written.
        second_keys: The keys after a first one, each with where it is written.
    """

    def __init__(self) -> None:
        """Start with nothing read."""
        super().__init__()
        self.shown: list[tuple[str, Node]] = []
        self.second_keys: list[tuple[KeyCondition, ScalarNode]] = []

    # -- keys --------------------------------------------------------------

    def keys(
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
            condition = self.condition(key)
            if condition is not None and condition in lines:
                line = lines[condition]
                self.report(key, f"{key.value} is already assigned on line {line}")
            elif condition is not None:
                lines[condition] = line_of(key)
            found.append((key, condition, value))
        return found

    def condition(self, key: ScalarNode) -> KeyCondition | None:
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

    # -- actions -----------------------------------------------------------

    def action(self, node: Node) -> Action | None:
        """Read what a key does.

        Args:
            node: The value of a key.

        Returns:
            The action, or None when it is wrong.
        """
        if isinstance(node, SequenceNode):
            return self._steps(node)
        if isinstance(node, ScalarNode):
            return self._word(node)
        if has_item(node, (_WAIT,)):
            self.report(node, f"{_WAIT} can only be in a list")
            return None
        action = self._item(node)
        # Not only for its type: the keys for the IME take no held modifiers along.
        return Steps((action,)) if isinstance(action, Step) else action

    def _word(self, node: ScalarNode) -> Action | None:
        """Read an action that is a key or the name of a command.

        Args:
            node: The word.

        Returns:
            The action, or None when it is wrong.
        """
        if node.value == _BLOCK:
            return Block()
        if node.value in COMMANDS:
            return Command(node.value)
        return self._keystroke(node)

    def _keystroke(self, node: ScalarNode) -> Keystroke | None:
        """Read a key to send.

        Args:
            node: The key.

        Returns:
            The step, or None when it is wrong.
        """
        if self.text(node, "an action") is None or self.condition(node) is None:
            return None
        return Keystroke(node.value)

    def _steps(self, node: SequenceNode) -> Steps | None:
        """Read things to send in order.

        Args:
            node: The list of them.

        Returns:
            The action, or None when something in it is wrong.
        """
        if not node.value:
            self.report(node, "the list is empty")
            return None
        steps = [self._step(item) for item in node.value]
        good = tuple(step for step in steps if step is not None)
        self._check_total_text(good, node)
        if len(good) != len(steps):
            return None
        if all(isinstance(step, Wait) for step in good):
            self.report(node, "the list only waits")
            return None
        return Steps(good)

    def _check_total_text(self, steps: Sequence[Step | Wait], node: Node) -> None:
        """Report a list that types too much, unless one of its texts is too long.

        Args:
            steps: The items that are right, but for the length of a text.
            node: The list.
        """
        lengths = [_utf16_length(step.text) for step in steps if isinstance(step, Text)]
        if max(lengths, default=0) <= _MAX_TEXT < sum(lengths):
            self.report(
                node,
                f"the texts of a list must be {_MAX_TEXT} characters or less in total: "
                f"{sum(lengths)}",
            )

    def _step(self, node: Node) -> Step | Wait | None:
        """Read one thing to send, in a list.

        Args:
            node: A key, or one of ``text``, ``date``, ``ime`` and ``wait``.

        Returns:
            The step, or None when it is wrong.
        """
        if isinstance(node, SequenceNode):
            self.report(node, "a list cannot be in a list")
            return None
        if isinstance(node, ScalarNode):
            if node.value in (_BLOCK, *COMMANDS):
                self.report(node, f"{node.value} cannot be in a list")
                return None
            return self._keystroke(node)
        if has_item(node, (_WAIT,)):
            return self._wait(node)
        # Not read further: with an alias, ``then`` can have itself in the list.
        is_then = has_item(node, ("then",))
        action = None if is_then else self._item(node)
        if isinstance(action, Step):
            return action
        if is_then or action is not None:
            self.report(
                node, "only keys, text, date, wait, ime: on and ime: off can be listed"
            )
        return None

    def _wait(self, node: Node) -> Wait | None:
        """Read how long to wait.

        Args:
            node: The item of the list.

        Returns:
            The wait, or None when it is wrong.
        """
        value = self.fields(node, _WAIT, (_WAIT,))[_WAIT][1]
        milliseconds = self.count(value, _WAIT, minimum=0, maximum=_MAX_WAIT)
        return None if milliseconds is None else Wait(milliseconds)

    def _item(self, node: Node) -> Step | Action | None:
        """Read an action written as a mapping.

        Args:
            node: The mapping.

        Returns:
            The action, or None when it is wrong.
        """
        found = {
            name: value
            for name, (_name, value) in self.fields(node, "an action", _ITEMS).items()
        }
        kinds = [name for name in found if name in _KINDS]
        if len(kinds) != 1:
            # An unknown item was reported already.
            if found or not node.value:
                self.report(node, f"an action is one of {', '.join(_KINDS)}")
            return None
        kind = kinds[0]
        stray = [name for name in found if name not in (kind, *_KINDS[kind])]
        for name in stray:
            self.report(found[name], f"{name} cannot be beside {kind}")
        read = {
            "text": self._text,
            "ime": self._ime,
            "show": self._show,
            "move_window": lambda value: self._move(value, found.get("distance")),
            "activate_app": lambda value: self._activate_app(value, found),
            "then": self._then,
        }.get(kind)
        action = read(found[kind]) if read else self._single(kind, found[kind])
        return None if stray else action

    def _single(self, kind: str, node: Node) -> Step | Action | None:
        """Read an action that is one value.

        Args:
            kind: Its name.
            node: The value.

        Returns:
            The action, or None when it is wrong.
        """
        text = self.text(node, kind)
        if text is None:
            return None
        if kind == "date":
            return self.date(text, node)
        if kind == "snap_window":
            return SnapWindow(text) if self._one_of(node, kind, _POSITIONS) else None
        make: dict[str, Callable[[str], Step | Action]] = {
            "activate_window": ActivateWindow,
            "balloon": Balloon,
        }
        return make[kind](text)

    def _text(self, node: Node) -> Text | None:
        """Read text to type.

        Args:
            node: The text.

        Returns:
            The step, also when it is too long; None when there is no text.
        """
        text = self.text(node, "text")
        if text is None:
            return None
        length = _utf16_length(text)
        if length > _MAX_TEXT:
            self.report(
                node,
                f"text must be {_MAX_TEXT} characters or less, "
                f"put a longer one in snippets: {length}",
            )
        return Text(text)

    def _one_of(self, node: Node, what: str, known: Sequence[str]) -> bool:
        """Check a value that can only be one of a few words.

        Args:
            node: The value, not empty.
            what: What it is, for the message.
            known: The words.

        Returns:
            Whether it is one of them.
        """
        if node.value in known:
            return True
        self.report(node, f"{what} must be one of {', '.join(known)}: {node.value}")
        return False

    def date(self, text: str, node: Node) -> Date | None:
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

    def _ime(self, node: Node) -> Keystroke | Command | None:
        """Read what to do with the IME.

        Args:
            node: The state to put it in, or ``toggle``.

        Returns:
            The action, or None when there is no such state.
        """
        text = self.text(node, "ime")
        if text is None:
            return None
        if text == "toggle":
            return Command(TOGGLE_IME)
        if text not in IME_KEYS:
            self.report(node, f"ime must be on, off or toggle: {text}")
            return None
        return Keystroke(IME_KEYS[text])

    def _move(self, node: Node, distance: Node | None) -> MoveWindow | None:
        """Read how to move a window.

        Args:
            node: The direction.
            distance: How far; None when it is not written.

        Returns:
            The action, or None when it is wrong.
        """
        direction = self.text(node, "move_window")
        if direction and not self._one_of(node, "move_window", _DIRECTIONS):
            direction = None
        pixels: int | None = _DEFAULT_DISTANCE
        if distance is not None and distance.value == _TO_EDGE:
            pixels = None
        elif distance is not None:
            pixels = self.count(distance, "distance", f" or {_TO_EDGE}")
        return MoveWindow(direction, pixels) if direction else None

    def _activate_app(self, node: Node, found: dict[str, Node]) -> ActivateApp | None:
        """Read which application to go to.

        Args:
            node: The pattern of its name.
            found: The whole action.

        Returns:
            The action, or None when it is wrong.
        """
        app = self.text(node, "activate_app")
        launch = self.text(found["launch"], "launch") if "launch" in found else None
        reverse = "reverse" in found and self.switch(found["reverse"], "reverse")
        return ActivateApp(app, launch, bool(reverse)) if app else None

    def _then(self, node: Node) -> Then | None:
        """Read what the second keys do.

        Args:
            node: The keys and their actions.

        Returns:
            The action.
        """
        assignments = []
        for key, condition, value in self.keys(node, "then"):
            if condition is not None:
                self.second_keys.append((condition, key))
            if has_item(value, ("then",)):
                self.report(value, "then cannot be in another then")
                continue
            if has_item(value, (DOUBLE_TAP,)):
                self.report(value, f"{DOUBLE_TAP} cannot be in then")
                continue
            action = self.action(value)
            if action is not None:
                assignments.append(Assignment(key.value, action))
        if isinstance(node, MappingNode) and not node.value:
            self.report(node, "then has no keys")
        return Then(tuple(assignments))

    # -- lists -------------------------------------------------------------

    def _show(self, node: Node) -> Show | ShowPages | None:
        """Read which lists to open.

        Args:
            node: A list, or the pages with their lists.

        Returns:
            The action, or None when it is wrong.
        """
        if isinstance(node, MappingNode):
            return self._pages(node)
        name = self.text(node, "show")
        if name in PAGE_LISTS:
            self.report(node, f"{name} can only be shown in a page")
        elif name is not None and self._one_of(node, "show", LISTS):
            self.shown.append((name, node))
            return Show(name)
        return None

    def _pages(self, node: MappingNode) -> ShowPages | None:
        """Read the pages of a window.

        Args:
            node: The names of the pages, each with its lists.

        Returns:
            The action, or None when there is no page.
        """
        pages = []
        for name, (_name, value) in self.fields(node, "show").items():
            lists = self.sequence(value, f"page {name}")
            if isinstance(value, SequenceNode) and not lists:
                self.report(value, f"page {name} has no lists")
            for item in lists:
                text = self.text(item, "a list to show")
                if text and self._one_of(item, "show", (*LISTS, *PAGE_LISTS)):
                    self.shown.append((text, item))
            pages.append((name, tuple(item.value for item in lists)))
        if not node.value:
            self.report(node, "show has no pages")
        return ShowPages(tuple(pages)) if pages else None
