"""What the keys do: replaced keys, taps, second keys, some windows only, commands."""

import logging
import re
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from desktop_io.platform.base import Focus
from desktop_io.platform.win import window
from desktop_io.platform.win.ime import WinImeProvider
from desktop_io.vk import get_key_names
from keyhac.actions import MoveWindow
from keyhac.core.sources import KeyBindingsSource
from keyhac.platform.fake import FakeImeProvider
from keyrein import engine_actions, locations
from tests.keyrein.conftest import Desktop, FakeWindow, Keyboard

Start = Callable[[str], Keyboard]

WIN_LAYER = """
keys:
  LWin: {hold: {layer: Main}}
layers:
  Main:
    keys: {K: Down, Ctrl-K: End, J: Left}
apps:
  - app: terminal|cmd
    layers: {Main: {keys: {K: Ctrl-K}}}
"""


def _wait_for(condition: Callable[[], bool]) -> None:
    """Wait for something done outside the hook."""
    limit = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < limit
        time.sleep(0.001)


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    """List the warnings and errors so far."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno >= logging.WARNING
    ]


def _go_to(board: Keyboard, app: str, title: str = "a", path: str = "/a") -> None:
    """Put another window in front."""
    board.keymap._focus_provider.focus = Focus(app, 1, title, "Class", path)


# -- replace ------------------------------------------------------------------


def test_a_replaced_key_is_the_other_key(keyboard: Start) -> None:
    """Pressed and released, alone and with a modifier."""
    board = keyboard("replace: {RAlt: Apps}")
    assert board.tap("RAlt") == ["Apps"]
    assert board.released == ["Apps"]
    assert board.tap("LShift", "RAlt") == ["Shift-Apps"]
    assert board.tap("LAlt", "A") == ["Alt-A"]


def test_a_replaced_key_has_the_assignments_of_the_other(keyboard: Start) -> None:
    """The replacement comes before everything else, also before the layers."""
    board = keyboard("""
replace: {RAlt: Apps, RCtrl: CapsLock}
keys: {Apps: F1, CapsLock: {hold: {layer: A}}}
layers: {A: {keys: {H: Left}}}
""")
    assert board.tap("RAlt") == ["F1"]
    assert board.tap("RCtrl", "H") == ["Left"]


def test_a_replacement_taken_out_of_the_file_ends(keyboard: Start) -> None:
    """After a reload."""
    board = keyboard("replace: {F1: F2}")
    assert board.reload("")
    assert board.tap("F1") == ["F1"]


# -- a Windows key that holds a layer -----------------------------------------


@pytest.mark.parametrize("key", ["LWin", "RWin"])
def test_a_windows_key_holds_a_layer_without_windows_knowing(
    keyboard: Start, key: str
) -> None:
    """The Start menu stays shut, and shortcuts such as Win + E do not start."""
    board = keyboard(WIN_LAYER.replace("LWin", key))
    assert board.tap(key) == []
    assert board.tap(key, "J") == ["Left"]
    assert board.tap(key, "LShift", "J") == ["Shift-Left"]
    assert board.tap(key, "E") == ["E"]
    assert board.hook.sent != []
    assert not {"LWin", "RWin", "(235)", "(218)"} & {*board.released, *board.held}


def test_the_other_windows_key_stays_one(keyboard: Start) -> None:
    """Only the key in the file is taken."""
    assert keyboard(WIN_LAYER).tap("RWin", "E") == ["Win-E"]


def test_both_windows_keys_can_hold_a_layer(keyboard: Start) -> None:
    """Each with its tap, and assigned for while the other one is held."""
    board = keyboard("""
keys:
  LWin: {tap: F1, hold: {layer: A}}
  RWin: {tap: F2, hold: {layer: A}}
layers: {A: {keys: {H: Left, RWin: F3}}}
""")
    assert [board.tap("LWin"), board.tap("RWin")] == [["F1"], ["F2"]]
    assert [board.tap("LWin", "H"), board.tap("RWin", "H")] == [["Left"], ["Left"]]
    assert board.down("LWin", "RWin") == ["F3"]
    board.up("RWin", "LWin")


def test_a_key_replaced_with_a_layer_key_holds_the_layer(keyboard: Start) -> None:
    """Also when that is a Windows key, which has another code by then."""
    board = keyboard("replace: {CapsLock: LWin}" + WIN_LAYER)
    assert board.tap("CapsLock", "J") == ["Left"]
    assert board.tap("CapsLock") == []


# -- a modifier with a tap ----------------------------------------------------


def test_a_modifier_with_a_tap_stays_a_modifier(keyboard: Start) -> None:
    """The tap comes only when no other key was pressed."""
    board = keyboard("keys: {RCtrl: {tap: F1}, Shift-RCtrl: {tap: [F2, F3]}}")
    assert board.tap("RCtrl") == ["F1"]
    assert board.tap("RCtrl", "C") == ["Ctrl-C"]
    assert board.tap("LCtrl") == []
    assert board.tap("LAlt", "RCtrl") == []
    assert board.tap("LShift", "RCtrl") == ["F2", "F3"]


@pytest.mark.parametrize("key", ["LAlt", "RAlt", "LWin", "RWin"])
@pytest.mark.parametrize("tap", ["F1", "minimize_window", "{then: {A: B}}"])
def test_a_tap_of_alt_or_win_opens_no_menu(keyboard: Start, key: str, tap: str) -> None:
    """Windows opens one unless another key goes down before the release."""
    board = keyboard(f"keys: {{{key}: {{tap: {tap}}}}}")
    board.down(key)
    board.hook.sent.clear()
    board.up(key)
    names = get_key_names()
    sent = [(names.vk_to_str(code), down) for code, down, _replay in board.hook.sent]
    assert sent[:3] == [("LCtrl", True), ("LCtrl", False), (key, False)]


def test_a_modifier_without_a_tap_is_left_alone(keyboard: Start) -> None:
    """Alt alone still opens the menu of the application."""
    board = keyboard("keys: {RCtrl: {tap: F1}}")
    board.tap("LAlt")
    assert board.hook.sent == []


# -- apps ---------------------------------------------------------------------


def test_assignments_of_apps_work_in_their_windows_only(keyboard: Start) -> None:
    """The others keep the ones for all windows."""
    board = keyboard("keys: {A: B, C: D}\napps: [{app: notepad, keys: {A: F1}}]")
    _go_to(board, "notepad")
    assert [board.tap("A"), board.tap("C")] == [["F1"], ["D"]]
    _go_to(board, "chrome")
    assert board.tap("A") == ["B"]


@pytest.mark.parametrize(
    ("condition", "matches"),
    [
        ("app: NOTEPAD.exe", True),
        ("app: note*|chrome", True),
        ("app: chrome", False),
        ('title: "*.txt"', True),
        ("class_name: class", True),
        ('focus_path: "*/Edit(*)"', True),
        ('focus_path: "*/Button(*)"', False),
        ("app: notepad, title: b.txt", False),
        ("app: notepad, title: a.txt", True),
    ],
)
def test_all_the_conditions_must_match(
    keyboard: Start, condition: str, matches: bool
) -> None:
    """With the patterns of Keyhac."""
    board = keyboard(f"apps: [{{{condition}, keys: {{A: F1}}}}]")
    _go_to(board, "notepad", "a.txt", "/notepad/Window(a.txt)/Edit(Text)")
    assert board.tap("A") == (["F1"] if matches else ["A"])


def test_the_lower_item_of_apps_is_stronger(keyboard: Start) -> None:
    """Key by key: what only the upper one assigns stays."""
    board = keyboard("""
apps:
  - {app: notepad, keys: {A: F1, B: F2}}
  - {title: a, keys: {A: F3}}
""")
    _go_to(board, "notepad")
    assert [board.tap("A"), board.tap("B")] == [["F3"], ["F2"]]


@pytest.mark.parametrize(
    ("everywhere", "notepad", "left", "right", "both"),
    [
        ("Ctrl-K", "LCtrl-K", "F2", "F1", "F1"),
        ("LCtrl-K", "Ctrl-K", "F2", "F2", "F2"),
        ("LCtrl-K", "RCtrl-K", "F1", "F2", "Ctrl-K"),
        ("LCtrl-K: F1, RCtrl-K", "Ctrl-K", "F2", "F2", "F2"),
        ("Ctrl-K", "LCtrl-RCtrl-K", "F1", "F1", "F2"),
    ],
)
def test_a_side_is_overridden_only_where_it_is_meant(
    keyboard: Start, everywhere: str, notepad: str, left: str, right: str, both: str
) -> None:
    """``Ctrl`` is either side, or both."""
    board = keyboard(
        f"keys: {{{everywhere}: F1}}\napps: [{{app: notepad, keys: {{{notepad}: F2}}}}]"
    )
    _go_to(board, "notepad")
    assert board.tap("LCtrl", "K") == [left]
    assert board.tap("RCtrl", "K") == [right]
    assert board.tap("LCtrl", "RCtrl", "K") == [both]
    _go_to(board, "chrome")
    assert board.tap("LCtrl", "K") == ["F1"]


def test_keys_for_both_sides_are_told_apart_in_the_list(keyboard: Start) -> None:
    """The list of key bindings shows what is left of an overridden assignment."""
    board = keyboard("keys: {Ctrl-K: F1}\napps: [{app: notepad, keys: {LCtrl-K: F2}}]")
    _go_to(board, "notepad")
    board.keymap.read_focus()
    shown = {
        row.extras["keys"]: row.payload for row in KeyBindingsSource().candidates()
    }
    assert shown == {"LCtrl-K": "F2", "RCtrl-K": "F1", "LCtrl-RCtrl-K": "F1"}


def test_a_side_is_overridden_beside_another_modifier(keyboard: Start) -> None:
    """The other one keeps what it meant."""
    board = keyboard(
        "keys: {Ctrl-Shift-K: F1}\napps: [{app: notepad, keys: {LCtrl-RShift-K: F2}}]"
    )
    _go_to(board, "notepad")
    pressed = [
        board.tap(ctrl, shift, "K")
        for ctrl in ("LCtrl", "RCtrl")
        for shift in ("LShift", "RShift")
    ]
    assert pressed == [["F1"], ["F2"], ["F1"], ["F1"]]


def test_a_tap_can_differ_in_some_windows(keyboard: Start) -> None:
    """Also that of a key that holds a layer."""
    board = keyboard("""
keys: {LWin: {tap: F1, hold: {layer: A}}, RCtrl: {tap: F2}}
layers: {A: {keys: {H: Left}}}
apps: [{app: notepad, keys: {LWin: {tap: F3}, RCtrl: {tap: F4}}}]
""")
    _go_to(board, "notepad")
    assert [board.tap("LWin"), board.tap("RCtrl")] == [["F3"], ["F4"]]
    _go_to(board, "chrome")
    assert [board.tap("LWin"), board.tap("RCtrl")] == [["F1"], ["F2"]]


def test_a_layer_can_differ_in_some_windows(keyboard: Start) -> None:
    """What is written with a modifier wins over one that passes on, wherever it is."""
    board = keyboard(WIN_LAYER)
    _go_to(board, "terminal")
    assert board.tap("LWin", "K") == ["Ctrl-K"]
    assert board.tap("LWin", "LShift", "K") == ["Ctrl-Shift-K"]
    assert board.tap("LWin", "LCtrl", "K") == ["End"]
    assert board.tap("LWin", "J") == ["Left"]
    _go_to(board, "chrome")
    assert board.tap("LWin", "K") == ["Down"]


def test_a_key_of_apps_is_listed_in_a_layer_that_blocks(keyboard: Start) -> None:
    """``unlisted: block`` stops it in the other windows only."""
    board = keyboard("""
keys: {LWin: {hold: {layer: A}}}
layers: {A: {unlisted: block, keys: {H: Left}}}
apps: [{app: notepad, layers: {A: {keys: {Z: F1}}}}]
""")
    _go_to(board, "notepad")
    assert board.tap("LWin", "Z") == ["F1"]
    _go_to(board, "chrome")
    assert board.tap("LWin", "Z") == []


# -- then ---------------------------------------------------------------------

TWO_KEYS = """
keys:
  LWin: {hold: {layer: Main}}
  F1: {then: {A: B, Ctrl-A: {text: x}}}
layers:
  Main:
    keys: {X: {then: {C: Ctrl-C, H: Left, D: block}}}
"""


def test_a_second_key_does_its_action_once(keyboard: Start) -> None:
    """The layer key is up by then."""
    board = keyboard(TWO_KEYS)
    assert board.tap("LWin", "X") == []
    assert board.tap("C") == ["Ctrl-C"]
    assert board.tap("C") == ["C"]


def test_a_second_key_must_match_as_it_is_written(keyboard: Start) -> None:
    """With its modifiers. Another key does nothing, and ends the wait."""
    board = keyboard(TWO_KEYS)
    board.tap("F1")
    assert board.tap("LCtrl", "A") == ["'x'"]
    board.tap("F1")
    assert board.tap("LShift", "A") == []
    assert board.tap("A") == ["A"]
    board.tap("F1")
    assert board.tap("Z") == []
    assert board.tap("Z") == ["Z"]


def test_a_second_key_can_be_blocked(keyboard: Start) -> None:
    """The application does not see it released either."""
    board = keyboard(TWO_KEYS)
    board.tap("LWin", "X")
    assert board.tap("D") == []
    assert "D" not in board.released


def test_the_wait_for_a_second_key_is_shown_by_its_name(keyboard: Start) -> None:
    """In the balloon that Keyhac shows while it waits."""
    board = keyboard(TWO_KEYS)
    shown: list[str | None] = []
    board.keymap._on_enter_multi_stroke = shown.append
    board.keymap._on_leave_multi_stroke = lambda: shown.append(None)
    board.tap("LWin", "X")
    board.tap("C")
    board.tap("F1")
    board.tap("A")
    assert shown == ["Main: X", None, "F1", None]


# -- the IME ------------------------------------------------------------------


@pytest.mark.parametrize(("before", "after"), [(True, False), (False, True)])
def test_the_ime_is_toggled(keyboard: Start, before: bool, after: bool) -> None:
    """No key is sent for it."""
    board = keyboard("keys: {F1: {ime: toggle}}")
    ime = board.keymap.ime_provider = FakeImeProvider(before)
    assert board.tap("F1") == []
    _wait_for(lambda: ime.status is after)


def test_the_ime_of_the_window_at_the_press_is_toggled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The focus can move before the other thread asks."""
    asked = []
    provider = WinImeProvider()
    monkeypatch.setattr(WinImeProvider, "_input_window", staticmethod(lambda: 1))
    monkeypatch.setattr(WinImeProvider, "_layout_has_ime", staticmethod(asked.append))
    bound = provider.for_current_window()
    monkeypatch.setattr(WinImeProvider, "_input_window", staticmethod(lambda: 2))
    bound.get_status()
    bound.set_status(True)
    provider.get_status()
    assert asked == [1, 1, 2]


def test_no_ime_is_toggled_when_no_window_has_the_focus(
    keyboard: Start, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not that of the window that comes to the front a moment later."""
    board = keyboard("keys: {F1: {ime: toggle}}")
    board.keymap.ime_provider = WinImeProvider()
    monkeypatch.setattr(WinImeProvider, "_input_window", staticmethod(lambda: None))
    board.tap("F1")
    assert _warnings(caplog) == ["No IME to toggle."]


@pytest.mark.parametrize(
    ("ime", "message"),
    [
        (FakeImeProvider(None), "No IME to toggle."),
        (None, "No IME to toggle."),
        (FakeImeProvider(True, accepts=False), "The IME did not take the change."),
    ],
)
def test_an_ime_that_cannot_be_toggled_is_told(
    keyboard: Start,
    caplog: pytest.LogCaptureFixture,
    ime: FakeImeProvider | None,
    message: str,
) -> None:
    """In the log, and the key stays taken."""
    board = keyboard("keys: {F1: {ime: toggle}}")
    board.keymap.ime_provider = ime
    assert board.tap("F1") == []
    _wait_for(lambda: bool(_warnings(caplog)))
    assert _warnings(caplog) == [message]


class _SlowIme(FakeImeProvider):
    """An IME of an application that answers only when the test lets it."""

    def __init__(self) -> None:
        """Start with the IME off, and the application busy."""
        super().__init__(False)
        self.asked = threading.Event()
        self.answers = threading.Event()
        self.changes: list[bool] = []

    def get_status(self) -> bool | None:
        """Answer when it can."""
        self.asked.set()
        assert self.answers.wait(10)
        return super().get_status()

    def set_status(self, on: bool) -> bool:
        """Note the change."""
        self.changes.append(on)
        return super().set_status(on)


@pytest.fixture
def slow_ime(keyboard: Start) -> Iterator[tuple[Keyboard, _SlowIme]]:
    """Press F1, which toggles the IME, in an application that does not answer yet.

    Yields:
        The keyboard and the IME.
    """
    board = keyboard("keys: {F1: {ime: toggle}, F2: F3}")
    ime = board.keymap.ime_provider = _SlowIme()
    assert board.tap("F1") == []
    assert ime.asked.wait(10)
    yield board, ime
    ime.answers.set()
    _wait_for(lambda: not engine_actions._ime_toggler._is_running)


def test_an_ime_that_hangs_does_not_hold_up_the_keys(
    slow_ime: tuple[Keyboard, _SlowIme],
) -> None:
    """Windows would take the hook out. Esc still goes to the application."""
    board, _ime = slow_ime
    assert board.tap("F2") == ["F3"]
    assert board.tap("Escape") == ["Escape"]


@pytest.mark.parametrize(
    ("more", "changes"), [(0, [True]), (1, [True, False]), (2, [True, False, True])]
)
def test_every_press_counts_while_the_ime_does_not_answer(
    slow_ime: tuple[Keyboard, _SlowIme], more: int, changes: list[bool]
) -> None:
    """They are done in order when it does."""
    board, ime = slow_ime
    for _ in range(more):
        board.tap("F1")
    ime.answers.set()
    _wait_for(lambda: not engine_actions._ime_toggler._is_running)
    assert ime.changes == changes


def test_an_ime_that_cannot_be_read_is_told_for_every_press(
    slow_ime: tuple[Keyboard, _SlowIme], caplog: pytest.LogCaptureFixture
) -> None:
    """Also for two presses that wait together."""
    board, ime = slow_ime
    board.keymap.ime_provider = FakeImeProvider(None)
    board.tap("F1")
    board.tap("F1")
    ime.answers.set()
    _wait_for(lambda: not engine_actions._ime_toggler._is_running)
    assert _warnings(caplog) == ["No IME to toggle."] * 2


@pytest.mark.parametrize(
    ("keys", "holder"),
    [
        ("keys: {F1: {ime: toggle}}", ()),
        (
            ("keys: {LWin: {hold: {layer: A}}}\n"
            "layers: {A: {keys: {F1: {ime: toggle}}}}"),
            ("LWin",),
        ),
    ],
)
def test_a_key_held_down_toggles_the_ime_once(
    keyboard: Start, keys: str, holder: tuple[str, ...]
) -> None:
    """Windows repeats it. Pressed again, it does so again."""
    board = keyboard(keys)
    ime = board.keymap.ime_provider = _SlowIme()
    ime.answers.set()
    board.down(*holder, "F1", "F1", "F1")
    board.up("F1")
    board.down("F1", "F1")
    board.up("F1", *holder)
    _wait_for(lambda: not engine_actions._ime_toggler._is_running)
    assert ime.changes == [True, False]


def test_a_tap_toggles_the_ime_every_time(keyboard: Start) -> None:
    """The key is up by the time a tap is done."""
    board = keyboard("keys: {RCtrl: {tap: {ime: toggle}}}")
    ime = board.keymap.ime_provider = _SlowIme()
    ime.answers.set()
    board.tap("RCtrl")
    board.tap("RCtrl")
    _wait_for(lambda: not engine_actions._ime_toggler._is_running)
    assert ime.changes == [True, False]


def test_a_release_that_was_missed_does_not_take_a_later_press(
    keyboard: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The key can be released on the screen of Ctrl + Alt + Delete."""
    now = 100.0
    monkeypatch.setattr(engine_actions.time, "monotonic", lambda: now)
    board = keyboard("keys: {F1: {ime: toggle}}")
    ime = board.keymap.ime_provider = _SlowIme()
    ime.answers.set()
    board.down("F1")
    now += 3
    board.tap("F1")
    monkeypatch.undo()
    _wait_for(lambda: not engine_actions._ime_toggler._is_running)
    assert ime.changes == [True, False]


def test_a_press_in_another_window_counts_too(
    slow_ime: tuple[Keyboard, _SlowIme],
) -> None:
    """While the first one does not answer."""
    board, ime = slow_ime
    other = board.keymap.ime_provider = FakeImeProvider(False)
    board.tap("F1")
    ime.answers.set()
    _wait_for(lambda: bool(other.status))
    assert ime.changes == [True]


def test_the_ime_can_be_toggled_after_a_thread_did_not_start(
    keyboard: Start, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows can be out of memory for a moment."""

    def fail(_thread: threading.Thread) -> None:
        """Do what Python does then."""
        raise RuntimeError("can't start new thread")

    board = keyboard("keys: {F1: {ime: toggle}}")
    ime = board.keymap.ime_provider = FakeImeProvider(False)
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", fail)
        board.tap("F1")
    assert _warnings(caplog) == ["The IME was not toggled: no thread could be started."]
    board.tap("F1")
    _wait_for(lambda: bool(ime.status))


# -- windows ------------------------------------------------------------------


def test_the_window_in_front_is_minimized(keyboard: Start) -> None:
    """And no other."""
    board = keyboard("keys: {F1: minimize_window}")
    front, other = FakeWindow("a", "a"), FakeWindow("b", "b")
    board.keymap.window_provider = Desktop(front, other)
    assert board.tap("F1") == []
    assert (front.done, other.done) == (["minimized"], [])


def test_minimizing_does_not_wait_for_the_application(
    keyboard: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``ShowWindow`` would, as long as an application that hangs."""
    asked = []
    monkeypatch.setattr(
        window.user32, "ShowWindowAsync", lambda *request: asked.append(request)
    )
    monkeypatch.setattr(window.user32, "ShowWindow", lambda *_request: pytest.fail())
    board = keyboard("keys: {F1: minimize_window}")
    board.keymap.window_provider = Desktop(window.WinWindow(1234))
    board.tap("F1")
    assert asked == [(1234, window.SW_MINIMIZE)]


def test_minimizing_without_a_window_does_nothing(
    keyboard: Start, caplog: pytest.LogCaptureFixture
) -> None:
    """The desktop can be in front."""
    board = keyboard("keys: {F1: minimize_window}")
    board.keymap.window_provider = Desktop()
    assert board.tap("F1") == []
    assert not [record for record in caplog.records if record.levelno > logging.INFO]


@pytest.mark.parametrize(
    ("written", "distance", "to_edge"),
    [("", 10, False), (", distance: 1", 1, False), (", distance: to_edge", 9999, True)],
)
def test_a_window_moves_as_far_as_written(
    keyboard: Start, written: str, distance: int, to_edge: bool
) -> None:
    """``distance`` can be left out."""
    board = keyboard(f"keys: {{F1: {{move_window: up{written}}}}}")
    board.keymap.read_focus()
    (action,) = board.keymap._effective_keytable().values()
    assert isinstance(action, MoveWindow)
    assert (action.direction, action.distance) == ("up", distance)
    assert action.window_edge is to_edge


def test_an_open_window_can_be_chosen(keyboard: Start) -> None:
    """From those that have a title."""
    board = keyboard("")
    front, untitled, other = (
        FakeWindow("chrome", "Tab"),
        FakeWindow("tool", ""),
        FakeWindow("notepad", "メモ"),
    )
    board.keymap.window_provider = Desktop(front, untitled, other)
    source = engine_actions.OpenWindows(board.keymap)
    rows = source.candidates()
    assert [row.display for row in rows] == ["chrome — Tab", "notepad — メモ"]
    source.on_chosen(rows[1], 0)
    assert (front.done, other.done) == ([], ["activated"])


# -- balloon ------------------------------------------------------------------


def test_a_balloon_is_shown_for_two_seconds(keyboard: Start) -> None:
    """The user interface adds ``pop_balloon`` to the engine."""
    board = keyboard("keys: {F1: {balloon: こんにちは}}")
    shown: list[tuple[str, float]] = []
    board.keymap.pop_balloon = lambda _name, text, seconds: shown.append(
        (text, seconds)
    )
    assert board.tap("F1") == []
    assert shown == [("こんにちは", 2.0)]


def test_without_a_user_interface_no_balloon_is_shown(
    keyboard: Start, caplog: pytest.LogCaptureFixture
) -> None:
    """As with ``--no-ui``. It is no mistake."""
    assert keyboard("keys: {F1: {balloon: a}}").tap("F1") == []
    assert not [record for record in caplog.records if record.levelno > logging.INFO]


# -- the manual ---------------------------------------------------------------

MANUAL = locations.shared_config().parents[1] / "docs" / "keymap.md"
EXAMPLES = re.findall(
    r"^```yaml\n(.*?)^```", MANUAL.read_text("utf-8"), re.MULTILINE | re.DOTALL
)


def test_the_manual_has_examples() -> None:
    """Else the next test would check nothing."""
    assert len(EXAMPLES) >= 2


@pytest.mark.parametrize("example", EXAMPLES)
def test_an_example_of_the_manual_loads(tmp_path: Path, example: str) -> None:
    """Each block can be copied into a file as it is."""
    path = tmp_path / "keymap.local.yml"
    path.write_text(example, encoding="utf-8")
    assert Keyboard(path).loaded
