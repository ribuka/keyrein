"""Reads YAML as text with line numbers, and collects every mistake found in it.

The types YAML gives to plain values are not used: ``on`` would become a
boolean and ``1`` a number, so that some keys would need quotes.
"""

from collections.abc import Collection
from dataclasses import dataclass

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode
from yaml.reader import ReaderError


@dataclass(frozen=True, order=True)
class Problem:
    """One mistake in a file.

    Attributes:
        line: The line it is on, counted from 1.
        message: What is wrong.
    """

    line: int
    message: str


class YamlSyntaxError(Exception):
    """The text is not YAML, so nothing in it can be read.

    Attributes:
        problem: The first mistake; what follows it cannot be told.
    """

    def __init__(self, problem: Problem) -> None:
        """Keep the mistake.

        Args:
            problem: The first mistake.
        """
        super().__init__(problem.message)
        self.problem = problem


def parse(data: bytes) -> Node | None:
    """Parse one YAML document.

    Args:
        data: The content of the file, in UTF-8 with or without a BOM.

    Returns:
        Its root node, or None when it holds nothing but comments.

    Raises:
        YamlSyntaxError: When it is not UTF-8 or not a single YAML document.
    """
    try:
        text = data.decode("utf-8-sig")
        return yaml.compose(text, Loader=yaml.SafeLoader)
    except UnicodeDecodeError as error:
        line = data.count(b"\n", 0, error.start) + 1
        raise YamlSyntaxError(Problem(line, "the file is not in UTF-8")) from error
    except ReaderError as error:
        line = text.count("\n", 0, error.position) + 1
        message = "a control character cannot be used here"
        raise YamlSyntaxError(Problem(line, message)) from error
    except yaml.MarkedYAMLError as error:
        line = error.problem_mark.line + 1 if error.problem_mark else 1
        raise YamlSyntaxError(Problem(line, error.problem or str(error))) from error


def line_of(node: Node) -> int:
    """Say where a node starts.

    Args:
        node: Any node.

    Returns:
        Its line, counted from 1.
    """
    return node.start_mark.line + 1


class NodeReader:
    """Reads nodes as the shapes a file format asks for.

    A method that cannot give what it was asked for reports why and returns
    None or leaves the item out, so that reading goes on to the next mistake.

    Attributes:
        problems: The mistakes found so far, in the order they were found.
    """

    def __init__(self) -> None:
        """Start with no mistakes."""
        self.problems: list[Problem] = []

    def report(self, node: Node, message: str) -> None:
        """Note a mistake.

        Args:
            node: Where it is.
            message: What is wrong.
        """
        self.problems.append(Problem(line_of(node), message))

    def text(self, node: Node, what: str) -> str | None:
        """Read a value as it is written.

        Args:
            node: The value.
            what: What it is, for the message.

        Returns:
            The text, or None when it is empty or not a plain value.
        """
        if not isinstance(node, ScalarNode):
            self.report(node, f"{what} must be a single value")
        elif not node.value:
            self.report(node, f"{what} is empty")
        else:
            return node.value
        return None

    def items(self, node: Node, what: str) -> list[tuple[ScalarNode, Node]]:
        """Read a mapping whose names mean something to the caller.

        Args:
            node: The mapping.
            what: What it is, for the message.

        Returns:
            The names and their values in the order of the file. A repeated name
            is not reported.
        """
        if not isinstance(node, MappingNode):
            if isinstance(node, ScalarNode) and not node.value:
                self.report(node, f"{what} is empty")
            else:
                self.report(node, f"{what} must be a list of 'name: value'")
            return []
        found = []
        for name, value in node.value:
            if self.text(name, f"a name in {what}") is not None:
                found.append((name, value))
        return found

    def fields(
        self, node: Node, what: str, known: Collection[str] | None = None
    ) -> dict[str, tuple[ScalarNode, Node]]:
        """Read a mapping in which every name appears once.

        Args:
            node: The mapping.
            what: What it is, for the message.
            known: The names it may have; None for any.

        Returns:
            The name and value nodes by name, without the wrong ones.
        """
        found: dict[str, tuple[ScalarNode, Node]] = {}
        for name, value in self.items(node, what):
            if known is not None and name.value not in known:
                self.report(name, f"unknown item in {what}: {name.value}")
            elif name.value in found:
                line = line_of(found[name.value][0])
                self.report(name, f"{name.value} is already written on line {line}")
            else:
                found[name.value] = (name, value)
        return found

    def sequence(self, node: Node, what: str) -> list[Node]:
        """Read a list.

        Args:
            node: The list.
            what: What it is, for the message.

        Returns:
            Its values, none when it is not a list.
        """
        if isinstance(node, SequenceNode):
            return node.value
        if isinstance(node, ScalarNode) and not node.value:
            self.report(node, f"{what} is empty")
        else:
            self.report(node, f"{what} must be a list")
        return []

    def switch(self, node: Node, what: str) -> bool | None:
        """Read ``true`` or ``false``.

        Args:
            node: The value.
            what: What it is, for the message.

        Returns:
            The value, or None when it is wrong.
        """
        text = self.text(node, what)
        if text is None:
            return None
        if text not in ("true", "false"):
            self.report(node, f"{what} must be true or false: {text}")
            return None
        return text == "true"

    def count(
        self,
        node: Node,
        what: str,
        alternative: str = "",
        minimum: int = 1,
        maximum: int | None = None,
    ) -> int | None:
        """Read a whole number within limits.

        Args:
            node: The value.
            what: What it is, for the message.
            alternative: What else it could have been, for the message.
            minimum: The smallest it can be.
            maximum: The largest it can be; None for any.

        Returns:
            The number, or None when it is wrong.
        """
        text = self.text(node, what)
        if text is None:
            return None
        if not (text.isascii() and text.isdigit() and int(text) >= minimum):
            limit = " above 0" if minimum == 1 else f", {minimum} or above"
            self.report(
                node, f"{what} must be a whole number{limit}{alternative}: {text}"
            )
            return None
        number = int(text)
        if maximum is not None and number > maximum:
            self.report(node, f"{what} must be {maximum} or less: {number}")
            return None
        return number
