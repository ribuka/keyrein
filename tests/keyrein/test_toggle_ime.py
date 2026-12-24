"""``ime: toggle``: once per press, in order, without holding up the keyboard."""

import logging
import threading
import time
from collections.abc import Callable, Iterator

import pytest

from desktop_io.platform.win.ime import WinImeProvider
from keyhac.platform.fake import FakeImeProvider
from keyrein import key_presses, toggle_ime
from tests.keyrein.conftest import Keyboard

Start = Callable[[str], Keyboard]

NO_FOCUS = "The IME was not toggled: no window has the focus."
NOT_READ = "The IME was not toggled: its state could not be read."
NO_THREAD = "The IME was not toggled: no thread was started."


class _Ime(FakeImeProvider):
    """The IME of an application that can be kept from answering.

    Attributes:
        asked: Set when it is asked.
        answers: The application answers while this is set.
        changes: The states it was put in, in order.
    """

    def __init__(self, status: bool | None = False) -> None:
        """Start with an application that answers."""
        super().__init__(status)
        self.asked = threading.Event()
        self.answers = threading.Event()
        self.answers.set()
        self.changes: list[bool] = []

    def get_status(self) -> bool | None:
        """Answer when the application does."""
        self.asked.set()
        assert self.answers.wait(10)
        return super().get_status()

    def set_status(self, on: bool) -> bool:
        """Note the change."""
        self.changes.append(on)
        return super().set_status(on)


def _finish() -> None:
    """Wait until every toggle asked for is done."""
    limit = time.monotonic() + 10
    while toggle_ime._toggler._is_running:
        assert time.monotonic() < limit
        time.sleep(0.001)


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    """List the warnings and errors so far."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno >= logging.WARNING
    ]


def _give(board: Keyboard, ime: FakeImeProvider) -> None:
    """Put a window with this IME in front."""
    board.keymap.ime_provider = ime


@pytest.fixture
def slow() -> Iterator[_Ime]:
    """Provide the IME of an application that does not answer until told to.

    Yields:
        The IME. It answers when the test is over, so that the thread ends.
    """
    ime = _Ime()
    ime.answers.clear()
    yield ime
    ime.answers.set()
    _finish()


@pytest.fixture
def busy(keyboard: Start, slow: _Ime) -> Keyboard:
    """Press F1, which toggles the IME, in the application that does not answer.

    Returns:
        The keyboard.
    """
    board = keyboard("keys: {F1: {ime: toggle}, F2: F3}")
    _give(board, slow)
    assert board.tap("F1") == []
    assert slow.asked.wait(10)
    return board


@pytest.mark.parametrize(("before", "after"), [(True, False), (False, True)])
def test_the_ime_is_toggled(keyboard: Start, before: bool, after: bool) -> None:
    """No key is sent for it."""
    board = keyboard("keys: {F1: {ime: toggle}}")
    ime = _Ime(before)
    _give(board, ime)
    assert board.tap("F1") == []
    _finish()
    assert ime.changes == [after]


# -- the window ---------------------------------------------------------------


def test_the_window_at_the_press_is_the_one(
    keyboard: Start, slow: _Ime, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another one can be in front by the time the first is asked."""
    asked = []
    front = [1]
    monkeypatch.setattr(WinImeProvider, "_input_window", lambda _self: front[0])
    monkeypatch.setattr(
        WinImeProvider, "_layout_has_ime", lambda _self, window: asked.append(window)
    )
    board = keyboard("keys: {F1: {ime: toggle}}")
    _give(board, slow)
    board.tap("F1")
    assert slow.asked.wait(10)
    _give(board, WinImeProvider())
    board.tap("F1")
    front[0] = 2
    slow.answers.set()
    _finish()
    assert {*asked} == {1}


def test_without_a_window_nothing_is_toggled(
    keyboard: Start, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not that of the window that comes to the front a moment later either."""
    monkeypatch.setattr(WinImeProvider, "_input_window", lambda _self: None)
    board = keyboard("keys: {F1: {ime: toggle}}")
    _give(board, WinImeProvider())
    assert board.tap("F1") == []
    assert _warnings(caplog) == [NO_FOCUS]


@pytest.mark.parametrize(
    ("ime", "message"),
    [
        (FakeImeProvider(None), NOT_READ),
        (FakeImeProvider(True, accepts=False), "The IME did not take the change."),
    ],
)
def test_every_press_that_fails_is_told(
    busy: Keyboard,
    slow: _Ime,
    caplog: pytest.LogCaptureFixture,
    ime: FakeImeProvider,
    message: str,
) -> None:
    """Also two that wait together."""
    _give(busy, ime)
    busy.tap("F1")
    busy.tap("F1")
    slow.answers.set()
    _finish()
    assert _warnings(caplog) == [message] * 2


def test_an_ime_that_raises_does_not_take_the_next_press(
    busy: Keyboard, slow: _Ime, caplog: pytest.LogCaptureFixture
) -> None:
    """It is told, and the ones that wait are done."""

    class Broken(FakeImeProvider):
        """One that fails in a way nobody thought of."""

        def get_status(self) -> bool | None:
            """Fail."""
            raise OSError("no")

    _give(busy, Broken())
    busy.tap("F1")
    _give(busy, slow)
    busy.tap("F1")
    slow.answers.set()
    _finish()
    assert _warnings(caplog) == ["Toggling the IME failed."]
    assert slow.changes == [True, False]


# -- an application that does not answer --------------------------------------


def test_other_keys_work_meanwhile(busy: Keyboard) -> None:
    """Windows would take out a hook that waits. Esc goes to the application."""
    assert busy.tap("F2") == ["F3"]
    assert busy.tap("Escape") == ["Escape"]


@pytest.mark.parametrize(
    ("more", "changes"),
    [(0, [True]), (1, [True, False]), (2, [True, False, True])],
)
def test_every_press_meanwhile_is_done_in_order(
    busy: Keyboard, slow: _Ime, more: int, changes: list[bool]
) -> None:
    """Two of them are not taken for none."""
    for _ in range(more):
        busy.tap("F1")
    slow.answers.set()
    _finish()
    assert slow.changes == changes


def test_a_press_in_another_window_meanwhile_is_done_too(
    busy: Keyboard, slow: _Ime
) -> None:
    """After the ones before it."""
    other = _Ime()
    _give(busy, other)
    busy.tap("F1")
    assert not other.asked.is_set()
    slow.answers.set()
    _finish()
    assert (slow.changes, other.changes) == ([True], [True])


def test_repeats_meanwhile_do_not_count(busy: Keyboard, slow: _Ime) -> None:
    """Only the new press does."""
    busy.down("F1", "F1", "F1")
    busy.up("F1")
    slow.answers.set()
    _finish()
    assert slow.changes == [True, False]


# -- keys held down -----------------------------------------------------------

LAYER = "keys: {LWin: {hold: {layer: A}}}\nlayers: {A: {keys: {F1: {ime: toggle}}}}"
TWO_WAYS = "keys: {Ctrl-F1: {ime: toggle}, Ctrl-Shift-F1: {ime: toggle}}"
OTHER_FIRST = "keys: {Ctrl-F1: {ime: toggle}, Ctrl-Shift-F1: F2}"


@pytest.mark.parametrize(
    ("text", "held"), [("keys: {F1: {ime: toggle}}", ()), (LAYER, ("LWin",))]
)
def test_a_key_held_down_toggles_once(
    keyboard: Start, text: str, held: tuple[str, ...]
) -> None:
    """Windows repeats it. Pressed again, it does so again."""
    board = keyboard(text)
    ime = _Ime()
    _give(board, ime)
    board.down(*held, "F1", "F1", "F1")
    board.up("F1")
    board.down("F1", "F1")
    board.up("F1", *held)
    _finish()
    assert ime.changes == [True, False]


@pytest.mark.parametrize(("text", "changes"), [(TWO_WAYS, [True]), (OTHER_FIRST, [])])
def test_a_repeat_stays_one_when_a_modifier_is_released(
    keyboard: Start, text: str, changes: list[bool]
) -> None:
    """The key has another assignment from then on, but was not pressed again."""
    board = keyboard(text)
    ime = _Ime()
    _give(board, ime)
    board.down("LCtrl", "LShift", "F1")
    board.up("LShift")
    board.down("F1", "F1")
    board.up("F1", "LCtrl")
    _finish()
    assert ime.changes == changes


def test_a_repeat_stays_one_when_the_file_is_loaded_again(keyboard: Start) -> None:
    """The assignment is a new one, the press is not."""
    text = "keys: {F1: {ime: toggle}}"
    board = keyboard(text)
    ime = _Ime()
    _give(board, ime)
    board.down("F1")
    assert board.reload(text)
    board.down("F1")
    board.up("F1")
    _finish()
    assert ime.changes == [True]


def test_a_tap_counts_every_time(keyboard: Start) -> None:
    """However long the key was held for it."""
    board = keyboard("keys: {RCtrl: {tap: {ime: toggle}}}")
    ime = _Ime()
    _give(board, ime)
    board.down("RCtrl", "RCtrl", "RCtrl")
    board.up("RCtrl")
    board.tap("RCtrl")
    _finish()
    assert ime.changes == [True, False]


def test_one_chosen_from_the_list_of_key_bindings_counts(keyboard: Start) -> None:
    """The key pressed last is Enter, held down or not."""
    board = keyboard("keys: {F1: {ime: toggle}}")
    ime = _Ime()
    _give(board, ime)
    board.down("Enter", "Enter")
    (action,) = board.keymap._effective_keytable().values()
    action()
    board.up("Enter")
    _finish()
    assert ime.changes == [True]


@pytest.mark.parametrize(("seconds", "changes"), [(2.0, [True]), (2.1, [True, False])])
def test_a_press_long_after_the_last_is_a_new_one(
    keyboard: Start,
    monkeypatch: pytest.MonkeyPatch,
    seconds: float,
    changes: list[bool],
) -> None:
    """The release can go missing, as on the screen of Ctrl + Alt + Delete."""

    class Clock:
        """A clock that moves when it is told to."""

        now = 100.0

        def monotonic(self) -> float:
            """Tell the time."""
            return self.now

    clock = Clock()
    monkeypatch.setattr(key_presses, "time", clock)
    board = keyboard("keys: {F1: {ime: toggle}}")
    ime = _Ime()
    _give(board, ime)
    board.down("F1")
    clock.now += seconds
    board.down("F1")
    board.up("F1")
    _finish()
    assert ime.changes == changes


# -- no thread ----------------------------------------------------------------


def test_the_next_press_works_after_a_thread_did_not_start(
    keyboard: Start, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows can be out of memory for a moment."""

    def fail(_thread: threading.Thread) -> None:
        """Do what Python does then."""
        raise RuntimeError("can't start new thread")

    board = keyboard("keys: {F1: {ime: toggle}}")
    ime = _Ime()
    _give(board, ime)
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", fail)
        board.tap("F1")
    assert _warnings(caplog) == [NO_THREAD]
    board.tap("F1")
    _finish()
    assert ime.changes == [True]
