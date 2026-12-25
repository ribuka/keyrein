"""Keys count from when they were moved, however late keyrein is told of it."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Windows-only platform layer", allow_module_level=True)

from collections.abc import Callable

from desktop_io.platform.base import KeyEvent
from desktop_io.platform.win import hook as hook_module
from desktop_io.vk import get_key_names
from tests.keyrein.conftest import Hands, Keyboard

TEXT = """
keys: {Space: {tap: Space, hold: {layer: L}}, RCtrl: {tap: F1}}
layers: {L: {keys: {H: Left}}}
"""


@pytest.mark.parametrize(
    ("tick", "time", "late"),
    [
        (5000, 5000, 0),
        (5000, 4990, 10),
        (5000, 4000, 1000),
        (5000, 3999, 0),
        (5000, 5010, 0),
        (5000, 0, 0),
        (4, 2**32 - 6, 10),
    ],
)
def test_the_hook_tells_how_late_it_is(
    monkeypatch: pytest.MonkeyPatch, tick: int, time: int, late: int
) -> None:
    """Not by a time that cannot be real. The clock starts over at 2 to the 32nd."""
    monkeypatch.setattr(hook_module.kernel32, "GetTickCount", lambda: tick)
    assert hook_module._late_ms(time) == late


def _tell(board: Keyboard, move: str, late_ms: int) -> list[str]:
    """Tell keyrein of a key late, one that it keeps from the application.

    Args:
        board: The keyboard.
        move: The key after ``+`` for a press or ``-`` for a release.
        late_ms: How late.

    Returns:
        What the application got meanwhile.
    """
    board.hook.received.clear()
    code = get_key_names().str_to_vk(move[1:])
    assert board.hook._on_key is not None
    board.hook._on_key(KeyEvent(code, move[0] == "+", late_ms=late_ms))
    return list(board.hook.received)


@pytest.fixture
def board(keyboard: Callable[[str], Keyboard], hands: Hands) -> Keyboard:
    """Provide a keyboard, which the hands play on.

    Returns:
        The keyboard.
    """
    hands.board = keyboard(TEXT)
    return hands.board


@pytest.mark.parametrize(
    ("milliseconds", "late", "received"),
    [(205, 10, ["Space"]), (210, 10, ["Space"]), (211, 10, []), (400, 199, [])],
)
def test_a_late_release_is_judged_by_its_time(
    board: Keyboard, hands: Hands, milliseconds: int, late: int, received: list[str]
) -> None:
    """The timer is late as well, as the same thread was busy."""
    hands.play(f"+Space ~{milliseconds}")
    assert _tell(board, "-Space", late) == received


@pytest.mark.parametrize(("milliseconds", "received"), [(190, ["Space"]), (191, [])])
def test_a_late_press_is_judged_by_its_time(
    board: Keyboard, hands: Hands, milliseconds: int, received: list[str]
) -> None:
    """The time is over earlier then."""
    _tell(board, "+Space", 10)
    assert hands.play(f"{milliseconds} -Space") == received


def test_a_late_key_does_not_end_the_time(board: Keyboard, hands: Hands) -> None:
    """The release before the end of it can be on its way."""
    hands.play("+Space ~210")
    assert _tell(board, "+X", 60) == []
    assert _tell(board, "-Space", 30) == ["Space", "X"]
    hands.play("-X +Space ~210")
    assert _tell(board, "+H", 60) == []
    assert hands.play("1") == ["Left"]
    hands.play("-H -Space")


@pytest.mark.parametrize(("milliseconds", "received"), [(210, ["F1"]), (211, [])])
def test_a_tap_that_does_not_wait_goes_by_the_same_time(
    board: Keyboard, hands: Hands, milliseconds: int, received: list[str]
) -> None:
    """As every key that has a time."""
    hands.play(f"+RCtrl {milliseconds}")
    assert _tell(board, "-RCtrl", 10) == received
    hands.play("-RCtrl")
