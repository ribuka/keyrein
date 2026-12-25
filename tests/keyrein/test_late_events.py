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


@pytest.fixture
def busy(board: Keyboard, monkeypatch: pytest.MonkeyPatch) -> Callable[[], list[str]]:
    """Keep the main thread from what the timers ask of it.

    Returns:
        Has the main thread do it, and gives what the application got.
    """
    asked: list[Callable[[], None]] = []
    monkeypatch.setattr(board.keymap, "call_on_main_thread", asked.append)

    def done() -> list[str]:
        board.hook.received.clear()
        while asked:
            asked.pop(0)()
        return list(board.hook.received)

    return done


def _late_ms(happened: int, told: int, phase: int) -> int:
    """Tell the time between two moments as a clock does that moves every 16 ms."""
    return (told + phase) // 16 * 16 - (happened + phase) // 16 * 16


@pytest.mark.parametrize("held", [195, 200])
@pytest.mark.parametrize("press_late", [0, 1, 10, 16, 40])
@pytest.mark.parametrize("release_late", [0, 1, 10, 16, 40])
def test_a_tap_is_one_however_late_it_is_told(
    board: Keyboard,
    hands: Hands,
    busy: Callable[[], list[str]],
    held: int,
    press_late: int,
    release_late: int,
) -> None:
    """Wherever the clock of Windows is between two of its moves."""
    for phase in range(16):
        assert _tell(board, "+Space", _late_ms(0, press_late, phase)) == []
        hands.play(str(held + release_late - press_late))
        late = _late_ms(held, held + release_late, phase)
        assert _tell(board, "-Space", late) == ["Space"], phase
        assert busy() == []


@pytest.mark.parametrize("release_late", [0, 1, 10, 16, 40])
def test_a_hold_that_is_told_late_is_no_tap(
    board: Keyboard,
    hands: Hands,
    busy: Callable[[], list[str]],
    release_late: int,
) -> None:
    """When it was longer than the clock of Windows can be wrong."""
    for phase in range(16):
        _tell(board, "+Space", 0)
        hands.play(str(232 + release_late))
        late = _late_ms(232, 232 + release_late, phase)
        assert _tell(board, "-Space", late) == [], phase
        assert busy() == []


@pytest.mark.parametrize("late", [0, 16])
def test_the_time_is_exact_when_the_thread_is_not_busy(
    board: Keyboard, hands: Hands, late: int
) -> None:
    """An event that is told at once can seem late, by one move of the clock."""
    _tell(board, "+Space", late)
    assert hands.play("200") == []
    assert _tell(board, "-Space", late) == ["Space"]
    _tell(board, "+Space", late)
    hands.play("201")
    assert _tell(board, "-Space", late) == []


def test_a_late_key_does_not_end_the_time(
    board: Keyboard, hands: Hands, busy: Callable[[], list[str]]
) -> None:
    """The release before the end of it can be on its way."""
    hands.play("+Space 205")
    assert _tell(board, "+X", 0) == []
    hands.play("1")
    assert _tell(board, "-Space", 0) == ["Space", "X"]
    assert busy() == []
    hands.play("-X +Space 205")
    assert _tell(board, "+H", 0) == []
    assert busy() == ["Left"]
    hands.play("-H -Space")


def test_a_late_key_does_not_end_the_time_of_a_late_timer(
    board: Keyboard, hands: Hands
) -> None:
    """The time between the press and the call tells that the thread was busy."""
    hands.play("+Space ~210")
    assert _tell(board, "+X", 60) == []
    assert _tell(board, "-Space", 30) == ["Space", "X"]
    hands.play("-X")


@pytest.mark.parametrize(("milliseconds", "received"), [(220, ["F1"]), (221, [])])
def test_a_tap_that_does_not_wait_goes_by_the_same_time(
    board: Keyboard, hands: Hands, milliseconds: int, received: list[str]
) -> None:
    """As every key that has a time: the latest that it can be."""
    hands.play(f"+RCtrl {milliseconds}")
    assert _tell(board, "-RCtrl", 36) == received
    hands.play("-RCtrl")
