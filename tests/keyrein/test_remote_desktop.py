"""Keys pressed on a screen of Remote Desktop go unchanged to the PC it shows."""

from collections.abc import Callable
from pathlib import Path

import pytest

from desktop_io.action import ThreadedAction
from tests.keyrein.conftest import Clock, Desktop, FakeWindow, Hands, Keyboard

Start = Callable[..., Keyboard]

LAYER = """
keys: {Muhenkan: {tap: F1, hold: {layer: Move}}}
layers: {Move: {keys: {J: Left, T: {text: hi}}}}
"""
DOUBLE_TAP = "keys: {P: {tap: End, double_tap: Home}}"
THEN = "keys: {X: {then: {C: F5}}}"
IN_LAYER = """
keys: {Muhenkan: {hold: {layer: Move}}}
layers:
  Move: {keys: {X: {then: {C: F5}}, P: {tap: End, double_tap: Home}}}
"""
REPLACE = "replace: {CapsLock: LCtrl}"
PLAIN = "keys: {A: B}"


def _go_to(board: Keyboard, app: str | None) -> None:
    """Put a window of another application in front; None for no window."""
    windows = [] if app is None else [FakeWindow(app, "a")]
    board.keymap.window_provider = Desktop(*windows)


@pytest.fixture
def start(keyboard: Callable[[str], Keyboard], hands: Hands) -> Start:
    """Provide a function that loads a file with an application in front.

    Returns:
        Takes the file and the application. The hands play on that keyboard.
    """

    def load(text: str, app: str) -> Keyboard:
        """Load the file."""
        hands.board = keyboard(text)
        _go_to(hands.board, app)
        return hands.board

    return load


def _assert_nothing_sent(board: Keyboard) -> None:
    """Check that the application got no key and no text from keyrein."""
    assert board.hook.sent == []
    assert board.hook.sent_text == []


# -- which keys pass ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "script", "unchanged", "assigned"),
    [
        (LAYER, "+Muhenkan +J -J -Muhenkan", ["Muhenkan", "J"], ["Left"]),
        (LAYER, "+Muhenkan +T -T -Muhenkan", ["Muhenkan", "T"], ["'hi'"]),
        (LAYER, "+Muhenkan -Muhenkan", ["Muhenkan"], ["F1"]),
        (DOUBLE_TAP, "+P -P +P -P 1000", ["P", "P"], ["Home"]),
        (DOUBLE_TAP, "+P -P 1000", ["P"], ["End"]),
        (THEN, "+X -X +C -C", ["X", "C"], ["F5"]),
        (REPLACE, "+CapsLock +C -C -CapsLock", ["CapsLock", "C"], ["Ctrl-C"]),
        ("keys: {Ctrl-K: F5}", "+LCtrl +K -K -LCtrl", ["Ctrl-K"], ["F5"]),
        ("keys: {RCtrl: {tap: F5}}", "+RCtrl -RCtrl", [], ["F5"]),
    ],
)
def test_keys_are_changed_only_outside_of_remote_desktop(
    start: Start,
    hands: Hands,
    text: str,
    script: str,
    unchanged: list[str],
    assigned: list[str],
) -> None:
    """Back in an application of this PC, the assignments work again."""
    board = start(text, "mstsc")
    assert hands.play(script) == unchanged
    _assert_nothing_sent(board)
    _go_to(board, "notepad")
    assert hands.play(script) == assigned


@pytest.mark.parametrize("app", ["mstsc", "MSTSC", "mstsc.exe", "Mstsc.Exe"])
def test_the_case_of_the_name_does_not_matter(start: Start, app: str) -> None:
    """Windows gives it as the file is written."""
    assert start(PLAIN, app).tap("A") == ["A"]


@pytest.mark.parametrize("app", [None, "", "mstsc2", "msrdc"])
def test_other_applications_are_not_remote_desktop(
    start: Start, app: str | None
) -> None:
    """Nor is a window that cannot be told."""
    board = start(PLAIN, "notepad")
    _go_to(board, app)
    assert board.tap("A") == ["B"]


def test_a_window_without_a_name_is_not_remote_desktop(
    start: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows does not tell the application of every window."""
    board = start(PLAIN, "mstsc")
    monkeypatch.setattr(FakeWindow, "app_name", None)
    assert board.tap("A") == ["B"]


def test_a_python_configuration_is_not_affected(tmp_path: Path) -> None:
    """Only the tests of Keyhac use one."""
    path = tmp_path / "config.py"
    path.write_text(
        "def configure(keymap):\n"
        '    keymap.define_keytable(focus_path_pattern="*")["A"] = "B"\n',
        encoding="utf-8",
    )
    board = Keyboard(path)
    _go_to(board, "mstsc")
    assert board.tap("A") == ["B"]


def test_keys_for_the_other_pc_are_not_recorded_in_a_macro(start: Start) -> None:
    """The recording goes on in the applications of this PC."""
    board = start(PLAIN, "mstsc")
    buffer = board.keymap.replay_buffer
    buffer.start_recording()
    board.tap("C")
    assert buffer.seq == []
    _go_to(board, "notepad")
    board.tap("C")
    assert len(buffer.seq) == 2


def test_the_keys_of_a_macro_pass_as_well(start: Start) -> None:
    """They follow the same rule as those of the keyboard."""
    board = start("keys: {A: B, P: play_macro}", "notepad")
    board.keymap.replay_buffer.start_recording()
    board.tap("A")
    board.keymap.replay_buffer.stop_recording()
    assert board.tap("P") == ["B"]
    board.down("P")
    _go_to(board, "mstsc")
    board.hook.received.clear()
    board.keymap.replay_buffer.playback()
    assert board.hook.received == ["A"]
    board.up("P")


def test_escape_does_not_stop_an_action(start: Start) -> None:
    """It is for the other PC."""
    board = start(PLAIN, "mstsc")
    action = ThreadedAction()
    with action.cancellable():
        assert board.tap("Escape") == ["Escape"]
        assert not action.cancelled()
        _go_to(board, "notepad")
        assert board.tap("Escape") == []
        assert action.cancelled()


# -- a key held while another window comes to the front -----------------------


@pytest.mark.parametrize("meanwhile", ["", "+J -J", "+Key", "+Key +Key +J -J"])
@pytest.mark.parametrize(
    ("before", "after"), [("notepad", "mstsc"), ("mstsc", "notepad")]
)
@pytest.mark.parametrize(
    ("text", "key"),
    [
        (LAYER, "Muhenkan"),
        (f"{REPLACE}\nkeys: {{LCtrl: {{tap: F1}}}}", "CapsLock"),
        ("keys: {LCtrl: {tap: F1}}", "LCtrl"),
    ],
)
def test_a_key_held_across_a_switch_is_released_and_does_no_tap(
    start: Start,
    hands: Hands,
    text: str,
    key: str,
    before: str,
    after: str,
    meanwhile: str,
) -> None:
    """With and without repeats, and another key in between."""
    board = start(text, before)
    received = hands.play(f"+{key}")
    _go_to(board, after)
    received += hands.play(meanwhile.replace("Key", key))
    received += hands.play(f"-{key}")
    assert not [name for name in received if name.endswith("F1")]
    assert board.held == set()
    assert board.keymap._modifier == 0


def test_a_layer_held_across_a_switch_does_not_change_the_keys_there(
    start: Start, hands: Hands
) -> None:
    """The layer key stays with keyrein, and the next key goes unchanged."""
    board = start(LAYER, "notepad")
    hands.play("+Muhenkan")
    _go_to(board, "mstsc")
    assert hands.play("+J -J -Muhenkan") == ["J"]
    _assert_nothing_sent(board)
    _go_to(board, "notepad")
    assert board.tap("J") == ["J"]


def test_a_layer_key_pressed_in_remote_desktop_holds_no_layer(
    start: Start, hands: Hands
) -> None:
    """The other PC has the press, so its repeats go on there."""
    board = start(LAYER, "mstsc")
    hands.play("+Muhenkan")
    _go_to(board, "notepad")
    assert hands.play("+Muhenkan +J -J -Muhenkan") == ["Muhenkan", "J"]
    _assert_nothing_sent(board)


def test_ctrl_pressed_in_remote_desktop_does_not_count_until_pressed_again(
    start: Start, hands: Hands
) -> None:
    """Windows takes it for held, as the application sees."""
    board = start("keys: {Ctrl-K: F5}", "mstsc")
    hands.play("+LCtrl")
    _go_to(board, "notepad")
    assert hands.play("+K -K -LCtrl") == ["Ctrl-K"]
    assert hands.play("+LCtrl +K -K -LCtrl") == ["F5"]


def test_an_action_goes_on_repeating_for_the_key_that_started_it(
    start: Start, hands: Hands
) -> None:
    """As it does when any other window comes to the front."""
    board = start(DOUBLE_TAP, "notepad")
    assert hands.play("+P -P +P") == ["Home"]
    _go_to(board, "mstsc")
    assert hands.play("+P +P -P") == ["Home", "Home"]
    assert hands.play("+P -P") == ["P"]


@pytest.mark.parametrize(("milliseconds", "goes_on"), [(2000, True), (2001, False)])
@pytest.mark.parametrize(
    ("before", "after", "first", "second"),
    [("notepad", "mstsc", "B", "A"), ("mstsc", "notepad", "A", "B")],
)
def test_a_press_after_a_missed_release_is_decided_anew(
    start: Start,
    hands: Hands,
    before: str,
    after: str,
    first: str,
    second: str,
    milliseconds: int,
    goes_on: bool,
) -> None:
    """Up to two seconds after the last press it counts as a repeat of that."""
    board = start(PLAIN, before)
    assert hands.play("+A") == [first]
    _go_to(board, after)
    expected = first if goes_on else second
    assert hands.play(f"{milliseconds} +A -A") == [expected]
    board.hook.held.clear()  # what the missed release left


# -- Alt + Tab ----------------------------------------------------------------


def test_alt_stays_held_while_the_windows_are_switched(
    start: Start, hands: Hands
) -> None:
    """The list of windows, which explorer shows, would close without it."""
    board = start(LAYER, "mstsc")
    assert hands.play("+LAlt +Tab -Tab") == ["Alt-Tab"]
    _go_to(board, "explorer")
    assert hands.play("+Tab -Tab") == ["Alt-Tab"]
    assert board.released == ["Tab", "Tab"]
    assert hands.play("-LAlt") == []
    _assert_nothing_sent(board)


# -- what waits for a key -----------------------------------------------------


@pytest.mark.parametrize(
    ("text", "before", "after", "received"),
    [
        (LAYER, "+Muhenkan", "-Muhenkan", []),
        (LAYER, "+Muhenkan", "+A -Muhenkan -A", ["A"]),
        (DOUBLE_TAP, "+P -P", "+A -A 1000", ["A"]),
        (DOUBLE_TAP, "+P -P", "+P -P 1000", ["P"]),
        (DOUBLE_TAP, "+P", "-P 1000", []),
        (DOUBLE_TAP, "+P -P", "1000 +A -A", ["A"]),
        (THEN, "+X -X", "+C -C", ["C"]),
    ],
)
def test_nothing_waits_on_in_remote_desktop(
    start: Start,
    hands: Hands,
    text: str,
    before: str,
    after: str,
    received: list[str],
) -> None:
    """Neither a key nor the end of the time does what waited."""
    board = start(text, "notepad")
    hands.play(before)
    board.hook.sent.clear()
    _go_to(board, "mstsc")
    assert hands.play(after) == received
    _assert_nothing_sent(board)
    _go_to(board, "notepad")
    assert hands.play("1000 +C -C") == ["C"]


@pytest.mark.parametrize("event", ["-X", "+A -A"])
def test_the_balloon_of_a_second_key_closes_at_the_next_event(
    start: Start, hands: Hands, event: str
) -> None:
    """Be it a press or a release."""
    board = start(THEN, "notepad")
    closed: list[bool] = []
    board.keymap._on_leave_multi_stroke = lambda: closed.append(True)
    hands.play("+X")
    _go_to(board, "mstsc")
    assert closed == []
    hands.play(event)
    assert closed == [True]
    if event != "-X":
        hands.play("-X")


@pytest.mark.parametrize(
    ("text", "before", "after"),
    [
        (THEN, "+X", "300 +X +X"),
        (f"replace: {{CapsLock: X}}\n{THEN}", "+CapsLock", "300 +CapsLock +CapsLock"),
        (THEN, "+X +LCtrl -LCtrl", "300 +X +X"),
        (THEN, "+X +LCtrl", "-LCtrl 300 +X +X"),
        (IN_LAYER, "+Muhenkan +X +LShift -LShift", "-Muhenkan 300 +X +X"),
        (IN_LAYER, "+Muhenkan +X", "300 +X +X"),
        (IN_LAYER, "+Muhenkan +X", "-Muhenkan 300 +X +X"),
        (IN_LAYER, "+Muhenkan +X -Muhenkan", "300 +X +X"),
        (IN_LAYER, "+Muhenkan +P", "300 +P +P"),
        (IN_LAYER, "+Muhenkan +P", "-Muhenkan 300 +P +P"),
        (IN_LAYER, "+Muhenkan +P", "300 -Muhenkan +P +P"),
        (IN_LAYER, "+Muhenkan +P -Muhenkan", "+P 300 +P"),
    ],
)
def test_a_key_held_since_before_does_not_wait_anew(
    start: Start, hands: Hands, text: str, before: str, after: str
) -> None:
    """Its repeats do nothing, and do not reach the other PC either."""
    board = start(text, "notepad")
    hands.play(before)
    _go_to(board, "mstsc")
    assert hands.play(after) == []
    _go_to(board, "notepad")
    assert hands.play("+C -C 1000") == ["C"]
    _assert_nothing_sent(board)
    for word in set(before.split()):
        if word[0] == "+" and f"-{word[1:]}" not in f"{before} {after}".split():
            hands.play(f"-{word[1:]}")


@pytest.mark.parametrize("key", ["LCtrl", "CapsLock"])
def test_a_modifier_held_for_a_second_key_is_released(
    start: Start, hands: Hands, key: str
) -> None:
    """It does not end the wait, and Windows takes it for held meanwhile."""
    board = start(f"{REPLACE}\n{THEN}", "notepad")
    hands.play(f"+X -X +{key}")
    _go_to(board, "mstsc")
    assert hands.play(f"+C -C +{key} -{key}") == ["Ctrl-C"]
    assert board.held == set()
    assert board.keymap._modifier == 0


def test_a_key_that_waited_works_again_when_pressed_anew(
    start: Start, hands: Hands
) -> None:
    """Only the press that was held then does nothing."""
    board = start(IN_LAYER, "notepad")
    hands.play("+Muhenkan +X")
    _go_to(board, "mstsc")
    hands.play("+X -X -Muhenkan")
    _go_to(board, "notepad")
    assert hands.play("+Muhenkan +X -X -Muhenkan +C -C") == ["F5"]


def test_a_late_timer_does_not_end_the_wait_after_its_own(
    start: Start, hands: Hands
) -> None:
    """Its time was over, but the second tap came before it was handled."""
    board = start(DOUBLE_TAP, "notepad")
    late: list[Callable[[], None]] = []
    board.keymap.call_on_main_thread = late.append
    assert hands.play("+P -P 200") == []
    assert hands.play("+P -P +P -P") == ["Home"]
    _go_to(board, "mstsc")
    late.pop()()
    _go_to(board, "notepad")
    hands.play("200")
    board.hook.received.clear()
    late.pop()()
    assert board.hook.received == ["End"]


# -- a list of keyrein --------------------------------------------------------


def test_a_list_gets_the_keys_over_remote_desktop(start: Start) -> None:
    """It could not be used, nor closed, otherwise."""
    board = start(PLAIN, "mstsc")
    seen: list[str] = []
    board.keymap._push_modal_input(lambda key: seen.append(str(key)))
    assert board.tap("C") == []
    assert seen == ["D-C"]
    board.keymap._pop_modal_input()
    assert board.tap("C") == ["C"]


# -- the setting --------------------------------------------------------------


@pytest.mark.parametrize(
    ("settings", "received"),
    [
        ("", ["A"]),
        ("settings: {}", ["A"]),
        ("settings: {tapping_term: 300}", ["A"]),
        ("settings: {pass_to_remote_desktop: true}", ["A"]),
        ("settings: {pass_to_remote_desktop: false}", ["B"]),
        ("settings: {tapping_term: 300, pass_to_remote_desktop: false}", ["B"]),
    ],
)
def test_the_keys_pass_unless_the_file_says_not_to(
    start: Start, settings: str, received: list[str]
) -> None:
    """For a PC where keyrein cannot be installed."""
    assert start(f"{settings}\n{PLAIN}", "mstsc").tap("A") == received


def test_what_waits_goes_on_when_the_keys_do_not_pass(
    start: Start, hands: Hands
) -> None:
    """Remote Desktop is an application as any other then."""
    text = f"settings: {{pass_to_remote_desktop: false}}\n{DOUBLE_TAP}"
    start(text, "mstsc")
    assert hands.play("+P -P 1000") == ["End"]
    assert hands.play("+P -P +P -P 1000") == ["Home"]


def test_a_reload_changes_it_for_the_next_key(start: Start, clock: Clock) -> None:
    """A key that is held then still ends where it was pressed."""
    off = f"settings: {{pass_to_remote_desktop: false}}\n{PLAIN}"
    board = start(off, "mstsc")
    assert board.tap("A") == ["B"]
    assert board.reload(PLAIN)
    assert board.down("A") == ["A"]
    assert board.reload(off)
    clock.now += 0.5
    assert board.down("A") == ["A"]
    board.up("A")
    assert board.held == set()
    assert board.tap("A") == ["B"]
