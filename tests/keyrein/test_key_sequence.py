"""The items of a list are sent in order, with time between them."""

import datetime
import logging
import queue
import threading
import time
from collections.abc import Callable

import pytest

from desktop_io.action import ThreadedAction
from desktop_io.platform.base import Focus
from keyhac.core.sources import KeyBindingsSource
from keyrein import key_sequence
from tests.keyrein.conftest import (
    INTERRUPTIONS,
    Desktop,
    FakeWindow,
    Hands,
    Keyboard,
)

Start = Callable[[str], Keyboard]
Play = Callable[[str, str], list[str]]

ABC = "keys: {H: [A, B, C]}"
LAYER = "Muhenkan: {tap: F1, hold: {layer: L}, hold_immediately: true}"


def _with(settings: str, text: str) -> str:
    """Put settings of the lists before the rest of a file."""
    return f"settings: {{key_sequence: {{{settings}}}}}\n{text}"


def _wait(milliseconds: int) -> str:
    """Let time pass so that every timer is in time, also one that starts meanwhile."""
    return " ".join(["1"] * milliseconds)


@pytest.fixture
def play(keyboard: Start, hands: Hands) -> Play:
    """Provide a function that loads a file and plays keys.

    Returns:
        Takes the file and the script, and gives what the application got.
    """

    def start(text: str, script: str) -> list[str]:
        """Load the file, and play the script."""
        hands.board = keyboard(text)
        return hands.play(script)

    return start


# -- the time between the items -----------------------------------------------


@pytest.mark.parametrize(
    ("items", "received"),
    [
        ("[Ctrl-Slash, Down]", ["Ctrl-Slash", "Down"]),
        ("[A, {text: xyz}, B]", ["A", "'xyz'", "B"]),
    ],
)
@pytest.mark.parametrize(
    ("settings", "delay"), [("", 30), ("delay_between_keys: 100", 100)]
)
def test_each_item_comes_when_the_time_since_the_one_before_is_over(
    play: Play,
    hands: Hands,
    items: str,
    received: list[str],
    settings: str,
    delay: int,
) -> None:
    """The first at the press. Nothing in one item is kept apart."""
    first, *others = received
    assert play(_with(settings, f"keys: {{H: {items}}}"), "+H") == [first]
    for item in others:
        assert hands.play(f"{delay - 1}") == []
        assert hands.play("1") == [item]
    assert hands.play("-H 1000 1000") == []


@pytest.mark.parametrize(
    ("items", "received"),
    [
        ("[Ctrl-Slash, Down]", ["Ctrl-Slash", "Down"]),
        ("[A, {text: xyz}, B]", ["A", "'xyz'", "B"]),
    ],
)
def test_without_time_between_them_all_come_at_the_press(
    play: Play, hands: Hands, items: str, received: list[str]
) -> None:
    """In one go, as Windows takes them."""
    text = _with("delay_between_keys: 0", f"keys: {{H: {items}}}")
    assert play(text, "+H") == received
    assert hands.play("-H 1000") == []


def test_a_reload_changes_the_time_from_the_next_press(
    play: Play, hands: Hands
) -> None:
    """In both directions."""
    play(ABC, "")
    assert hands.board.reload(_with("delay_between_keys: 0", ABC))
    assert hands.play("+H -H") == ["A", "B", "C"]
    assert hands.board.reload(_with("delay_between_keys: 50", ABC))
    assert hands.play("+H -H 49") == ["A"]
    assert hands.play("1 50") == ["B", "C"]


@pytest.mark.parametrize("action", ["A", "[A]", "{text: xyz}", "{ime: on}"])
def test_what_is_not_two_items_does_not_wait(
    play: Play, hands: Hands, action: str
) -> None:
    """Pressed twice in a row, and held down, whatever the settings of the lists."""
    text = _with("repeat_while_held: false", f"keys: {{H: {action}}}")
    assert len(play(text, "+H -H +H +H +H -H")) == 4
    assert hands.play("1000") == []


# -- wait ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("items", "times"),
    [
        ("[A, {wait: 10}, B, C]", [0, 10, 40]),
        ("[A, {wait: 0}, B, C]", [0, 0, 30]),
        ("[A, {wait: 300}, B, C]", [0, 300, 330]),
        ("[A, {wait: 10}, {wait: 25}, B, C]", [0, 35, 65]),
        ("[A, {wait: 0}, {wait: 25}, B, C]", [0, 25, 55]),
        ("[{wait: 50}, A, B, C]", [50, 80, 110]),
        ("[{wait: 0}, A, B, C]", [0, 30, 60]),
        ("[{wait: 20}, {wait: 30}, A, B, C]", [50, 80, 110]),
        ("[A, B, C, {wait: 500}]", [0, 30, 60]),
    ],
)
def test_a_wait_takes_the_place_of_the_time_between(
    play: Play, hands: Hands, items: str, times: list[int]
) -> None:
    """Also when it is shorter. Several in a row add up."""
    came = [(0, key) for key in play(f"keys: {{H: {items}}}", "+H")]
    for milliseconds in range(1, 200 if times[1] < 300 else 400):
        came += [(milliseconds, key) for key in hands.play("1")]
    hands.play("-H")
    assert came == list(zip(times, "ABC", strict=True))


@pytest.mark.parametrize(
    ("items", "end"),
    [
        ("[A, B]", 60),
        ("[A, B, {wait: 100}]", 130),
        ("[A, B, {wait: 10}]", 40),
        ("[A, B, {wait: 0}]", 30),
        ("[A, {wait: 60}]", 60),
    ],
)
def test_the_list_after_it_waits_for_the_end(play: Play, items: str, end: int) -> None:
    """The end is that of the wait written last, or else of the time between."""
    text = f"keys: {{H: {items}, J: [X, Y]}}"
    assert "X" not in play(text, f"+H -H +J -J {_wait(end - 1)}")


@pytest.mark.parametrize(
    ("items", "end"),
    [("[A, B]", 60), ("[A, B, {wait: 0}]", 30), ("[A, {wait: 60}]", 60)],
)
def test_the_list_after_it_begins_at_the_end(play: Play, items: str, end: int) -> None:
    """Not later."""
    text = f"keys: {{H: {items}, J: [X, Y]}}"
    assert play(text, f"+H -H +J -J {_wait(end)}")[-1] == "X"


def test_the_date_is_that_of_the_moment_it_is_sent(
    play: Play, hands: Hands, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Midnight can pass meanwhile."""
    now = datetime.datetime(2026, 12, 31, 23, 59, 59)
    monkeypatch.setattr(key_sequence, "_now", lambda: now)
    text = "keys: {H: [{date: '%d'}, {wait: 1000}, {date: '%d'}]}"
    assert play(text, "+H -H") == ["'31'"]
    now += datetime.timedelta(seconds=1)
    assert hands.play("1000") == ["'01'"]


def test_the_hook_does_not_wait(keyboard: Start) -> None:
    """The limit is far from both: a slow machine, and a hook that waits."""
    board = keyboard("keys: {H: [A, {wait: 5000}, B]}")
    pressed = time.perf_counter()
    assert board.down("H") == ["A"]
    assert time.perf_counter() - pressed < 2.5
    board.up("H")
    board.keymap.key_sequences.cancel()


def test_the_next_item_comes_on_a_real_timer(keyboard: Start) -> None:
    """It is sent on the main thread, not on that of the timer."""
    board = keyboard("keys: {H: [A, {wait: 1}, B]}")
    handed: queue.Queue[tuple[Callable[[], None], int]] = queue.Queue()
    board.keymap._set_main_thread_dispatcher(
        lambda callback: handed.put((callback, threading.get_ident()))
    )
    assert board.down("H") == ["A"]
    callback, thread = handed.get(timeout=10)
    assert thread != threading.get_ident()
    assert board.hook.received == ["A"]
    callback()
    assert board.hook.received == ["A", "B"]
    board.up("H")
    board.keymap.key_sequences.cancel()


# -- what happens meanwhile ---------------------------------------------------


@pytest.mark.parametrize(
    ("text", "script"),
    [
        (ABC, "+H -H"),
        (f"keys: {{{LAYER}}}\nlayers: {{L: {{{ABC}}}}}", "+Muhenkan +H -H -Muhenkan"),
        (f"keys: {{{LAYER}}}\nlayers: {{L: {{{ABC}}}}}", "+Muhenkan +H -Muhenkan -H"),
        ("keys: {Shift-H: [A, B, C]}", "+LShift +H -H -LShift"),
        ("keys: {X: {then: {H: [A, B, C]}}}", "+X -X +H -H"),
        ("keys: {RCtrl: {tap: [A, B, C]}}", "+RCtrl -RCtrl"),
        ("keys: {H: {double_tap: [A, B, C]}}", "+H -H +H -H"),
        ("apps: [{app: testapp, keys: {H: [A, B, C]}}]", "+H -H"),
    ],
)
def test_it_goes_on_when_the_keys_are_released(
    play: Play, hands: Hands, text: str, script: str
) -> None:
    """Wherever the list is written."""
    assert play(text, script) == ["A"]
    assert hands.play("30 30") == ["B", "C"]
    assert hands.play("1000") == []
    assert hands.board.held == set()


def test_held_modifiers_are_let_go_of_for_each_item(play: Play, hands: Hands) -> None:
    """In between, the application sees them held."""
    text = "keys: {Shift-H: [A, Ctrl-B, {text: x}]}"
    assert play(text, "+LShift +H") == ["A"]
    for received in ("Ctrl-B", "'x'"):
        assert hands.board.held == {"LShift"}
        assert hands.play("30") == [received]
    assert hands.play("-H +F5 -F5") == ["Shift-F5"]
    hands.play("-LShift")


def test_it_goes_on_in_another_window(play: Play, hands: Hands) -> None:
    """Also when that has another assignment for the key."""
    text = f"{ABC}\napps: [{{app: notepad, keys: {{H: F9}}}}]"
    assert play(text, "+H -H") == ["A"]
    keymap = hands.board.keymap
    keymap._focus_provider.focus = Focus("notepad", 1, "a", "Class", "/a")
    assert hands.play("+F5 -F5 30 30") == ["F5", "B", "C"]


def _show_remote_desktop(board: Keyboard) -> None:
    """Put a screen of Remote Desktop in front."""
    board.keymap.window_provider = Desktop(FakeWindow("mstsc", "a"))


def test_the_rest_does_not_go_to_remote_desktop(play: Play, hands: Hands) -> None:
    """Nor does the list after it. Back here, the next press sends a whole one."""
    play(ABC, "+H -H +H -H")
    _show_remote_desktop(hands.board)
    assert hands.play("30 30 30 1000") == []
    hands.board.keymap.window_provider = Desktop(FakeWindow("notepad", "a"))
    assert hands.play("1000") == []
    assert hands.play("+H -H 30 30") == ["A", "B", "C"]


def test_only_the_moment_an_item_is_sent_counts(play: Play, hands: Hands) -> None:
    """Remote Desktop was in front in between."""
    play(ABC, "+H -H")
    _show_remote_desktop(hands.board)
    assert hands.play("29") == []
    hands.board.keymap.window_provider = Desktop(FakeWindow("notepad", "a"))
    assert hands.play("1 30") == ["B", "C"]


def test_it_goes_to_remote_desktop_when_the_keys_are_to(
    play: Play, hands: Hands
) -> None:
    """With ``pass_to_remote_desktop: false``."""
    play(f"settings: {{pass_to_remote_desktop: false}}\n{ABC}", "")
    _show_remote_desktop(hands.board)
    assert hands.play("+H -H 30 30") == ["A", "B", "C"]


@pytest.mark.parametrize(
    ("more", "script", "received"),
    [
        ("", "+Escape -Escape", ["Escape"]),
        ("Escape: F9", "+Escape -Escape", ["F9"]),
        ("Escape: {tap: F9, double_tap: F10}", "+Escape -Escape 200", ["F9"]),
        ("", "+LShift +Escape -Escape -LShift", ["Shift-Escape"]),
    ],
)
def test_esc_ends_all_lists(
    play: Play, hands: Hands, more: str, script: str, received: list[str]
) -> None:
    """It does its own as well."""
    text = f"keys: {{H: [A, B, C], J: [X, Y], {more}}}"
    assert play(text, "+H -H +J -J +H -H") == ["A"]
    assert hands.play(script) == received
    assert hands.play("1000 1000") == []
    assert hands.ring_all() == []


def test_esc_that_stops_a_running_action_ends_a_list_as_well(
    play: Play, hands: Hands, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Such as one that moves a window. The application does not get that Esc."""
    assert play(ABC, "+H -H +H -H") == ["A"]
    monkeypatch.setattr(ThreadedAction, "cancel_all", lambda: True)
    assert hands.play("+Escape") == []
    monkeypatch.undo()
    assert hands.play("1000 1000") == []
    hands.play("-Escape")


def test_esc_on_a_screen_of_remote_desktop_ends_a_list(
    play: Play, hands: Hands
) -> None:
    """Also when that is not in front any more as the next item is due."""
    assert play("keys: {H: [A, {wait: 1000}, B]}", "+H -H") == ["A"]
    _show_remote_desktop(hands.board)
    assert hands.play("+Escape -Escape") == ["Escape"]
    hands.board.keymap.window_provider = Desktop(FakeWindow("notepad", "a"))
    assert hands.play("1000 1000") == []


def test_a_key_replaced_with_esc_ends_a_list(play: Play, hands: Hands) -> None:
    """And Esc does not when it is another key."""
    text = f"replace: {{CapsLock: Escape, Escape: F9}}\n{ABC}"
    assert play(text, "+H -H +Escape -Escape 30") == ["A", "F9", "B"]
    assert hands.play("+CapsLock -CapsLock 1000") == ["Escape"]


def test_a_list_of_esc_itself_is_sent(play: Play) -> None:
    """While the key is held as well. It ends the one before."""
    text = "keys: {H: [A, B, C], Escape: [X, Y]}"
    script = f"+H -H +Escape {_wait(20)} +Escape {_wait(20)} +Escape -Escape"
    assert play(text, f"{script} {_wait(500)}") == ["A", "X", "Y"]


def test_esc_ends_the_list_of_a_tap_that_waited(play: Play, hands: Hands) -> None:
    """That was pressed before it."""
    text = "keys: {H: {tap: [A, B, C], double_tap: F9}}"
    assert play(text, "+H -H +Escape -Escape") == ["A", "Escape"]
    assert hands.play("1000 1000") == []


@pytest.mark.parametrize("interrupt", INTERRUPTIONS)
def test_an_interrupted_list_is_not_gone_on_with(
    play: Play, hands: Hands, interrupt: Callable[[Keyboard], None]
) -> None:
    """Nor are those after it, not even when the timer was already on its way."""
    text = "keys: {H: [A, B, C], J: [X, Y]}"
    assert play(text, "+H -H +J -J") == ["A"]
    interrupt(hands.board)
    assert hands.play("30 30 30 1000") == []
    assert hands.ring_all() == []
    assert hands.board.held == set()


def test_a_timer_that_comes_too_late_does_nothing(play: Play, hands: Hands) -> None:
    """Its list was ended, and another one is being sent."""
    play(ABC, "+H -H +Escape -Escape +H -H")
    hands._timers[0].function()
    assert hands.play("29") == []
    assert hands.play("1") == ["B"]


def test_the_repeats_of_the_key_are_ignored(play: Play) -> None:
    """Up to the end of the time after the last item."""
    text = "keys: {H: [A, B, {wait: 100}]}"
    script = "+H 10 +H 10 +H 10 +H 50 +H 49 +H -H"
    assert play(text, f"{script} {_wait(500)}") == ["A", "B"]


@pytest.mark.parametrize(
    ("script", "received"),
    [
        ("+J -J +K -K", "ABCXYPQ"),
        ("+K -K +J -J", "ABCPQXY"),
        ("+H -H +J -J", "ABCABCXY"),
        ("+J +J +J -J", "ABCXY"),
    ],
)
def test_the_lists_are_sent_in_the_order_of_the_presses(
    play: Play, script: str, received: str
) -> None:
    """One is over before the next begins."""
    text = "keys: {H: [A, B, C], J: [X, Y], K: [P, Q]}"
    assert play(text, f"+H -H {script} {_wait(500)}") == [*received]


def test_there_is_time_between_two_lists(play: Play, hands: Hands) -> None:
    """As much as between two items."""
    assert play("keys: {H: [A, B]}", "+H -H +H -H 30") == ["A", "B"]
    assert hands.play("29") == []
    assert hands.play("1") == ["A"]


def test_a_key_that_sends_no_list_gets_in_between(play: Play) -> None:
    """At once, whether it is assigned or not."""
    text = "keys: {H: [A, B, C], J: Left}"
    script = "+H -H +F5 -F5 30 +J -J 30"
    assert play(text, script) == ["A", "F5", "B", "Left", "C"]


@pytest.mark.parametrize("failing", [0, 1, 2])
def test_after_an_error_the_next_list_is_sent(
    play: Play,
    hands: Hands,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failing: int,
) -> None:
    """The rest of its own is not. The key stays away from the application."""
    play("keys: {H: [{text: a}, {text: b}, {text: c}], J: [X, Y]}", "")
    send_text = hands.board.hook.send_text

    def fail(text: str) -> None:
        """Send all but one of the texts."""
        if text == "abc"[failing]:
            raise OSError("no more keys")
        send_text(text)

    monkeypatch.setattr(hands.board.hook, "send_text", fail)
    received = hands.play(f"+H -H +J -J {_wait(200)}")
    assert received == [*["'a'", "'b'"][:failing], "X", "Y"]
    (record,) = [each for each in caplog.records if each.levelno == logging.ERROR]
    assert record.exc_info is not None
    assert "no more keys" in str(record.exc_info[1])


def test_what_windows_does_not_take_ends_the_list(
    play: Play,
    hands: Hands,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """It raises no error, as with a window of an administrator in front."""
    play("keys: {H: [{text: a}, B], J: [X, Y]}", "")

    def refuse(_text: str) -> None:
        """Count it, as the keyboard hook of Windows does."""
        hands.board.hook.send_failures += 1

    monkeypatch.setattr(hands.board.hook, "send_text", refuse)
    assert hands.play(f"+H -H +J -J {_wait(200)}") == ["X", "Y"]
    assert "The rest of a list was not sent." in caplog.messages


def test_what_is_sent_together_is_not_cut_short(
    play: Play, hands: Hands, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Up to the next pause, all of it goes out, also the modifiers held again."""
    text = "keys: {Shift-H: [Ctrl-A, {text: a}, B, {wait: 10}, C]}"
    play(_with("delay_between_keys: 0", text), "")

    def refuse(_text: str) -> None:
        """Count it, as the keyboard hook of Windows does."""
        hands.board.hook.send_failures += 1

    monkeypatch.setattr(hands.board.hook, "send_text", refuse)
    assert hands.play("+LShift +H") == ["Ctrl-A", "B"]
    assert hands.board.held == {"LShift"}
    assert hands.play("-H 1000 -LShift") == []


# -- the key held down --------------------------------------------------------

#: By where the list is written: the file, and what is pressed before the key is held.
HELD = {
    "keys": ("keys: {H: [A, B, C]}", ""),
    "layer": (f"keys: {{{LAYER}}}\nlayers: {{L: {{{ABC}}}}}", "+Muhenkan"),
    "then": ("keys: {X: {then: {H: [A, B, C]}}}", "+X -X"),
    "tap": ("keys: {H: {tap: [A, B, C], double_tap: F9}}", ""),
    "double_tap": ("keys: {H: {tap: F9, double_tap: [A, B, C]}}", "+H 50 -H 50"),
}


#: H held for a second, and repeated every 33 ms.
HOLDING = f"+H {' '.join([f'{_wait(33)} +H'] * 30)} {_wait(10)}"


@pytest.mark.parametrize("term", [200, 1000])
@pytest.mark.parametrize("place", HELD)
@pytest.mark.parametrize(
    ("settings", "repeats"),
    [
        ("", True),
        ("repeat_while_held: true", True),
        ("repeat_while_held: false", False),
    ],
)
def test_a_held_key_sends_whole_lists(
    play: Play, hands: Hands, place: str, term: int, settings: str, repeats: bool
) -> None:
    """Or one, as the setting says. No new one begins after the release."""
    text, before = HELD[place]
    settings = f"settings: {{tapping_term: {term}, key_sequence: {{{settings}}}}}"
    play(f"{settings}\n{text}", before)
    # Longer by the time a tap can wait: the repeats come before it is decided.
    received = hands.play(f"{HOLDING} {HOLDING}")
    begun = received.count("A")
    received += hands.play(f"-H {_wait(500)}")
    hands.play("-Muhenkan" if place == "layer" else "")
    assert received == ["A", "B", "C"] * begun
    assert begun >= 2 if repeats else begun == 1


@pytest.mark.parametrize(
    ("settings", "repeats"), [("", True), ("repeat_while_held: false", False)]
)
@pytest.mark.parametrize("elsewhere", ["", ", {app: notepad, keys: {H: F9}}"])
def test_a_key_held_into_another_window_goes_on(
    play: Play, hands: Hands, settings: str, repeats: bool, elsewhere: str
) -> None:
    """The key itself does not get there, nor what it is assigned to there."""
    text = f"apps: [{{app: testapp, keys: {{H: [A, B]}}}}{elsewhere}]"
    received = play(_with(settings, text), "+H 30 30")
    keymap = hands.board.keymap
    keymap._focus_provider.focus = Focus("notepad", 1, "a", "Class", "/a")
    received += hands.play("+H 30 30 +H 30 30 -H")
    assert received == ["A", "B"] * (3 if repeats else 1)
    assert hands.play("+H -H") == (["F9"] if elsewhere else ["H"])


def test_a_key_held_longer_than_its_modifier_goes_on(play: Play) -> None:
    """It does not become the key without the modifier."""
    text = "keys: {Shift-H: [A, B]}"
    script = "+LShift +H 30 30 -LShift +H 30 30 -H"
    assert play(text, script) == ["A", "B"] * 2


def test_a_key_held_longer_than_its_layer_is_looked_up_anew(play: Play) -> None:
    """As a key that sends no list."""
    text = f"keys: {{{LAYER}}}\nlayers: {{L: {{keys: {{H: [A, B]}}}}}}"
    assert play(text, "+Muhenkan +H 30 30 -Muhenkan +H -H") == ["A", "B", "H"]


def test_a_layer_pressed_later_does_not_take_a_held_key(play: Play) -> None:
    """The press was for the list, and nothing else is done for it."""
    text = _with(
        "repeat_while_held: false",
        f"keys: {{{LAYER}, H: [A, B]}}\nlayers: {{L: {{keys: {{H: F9}}}}}}",
    )
    script = "+H 30 30 +Muhenkan +H 30 30 -H +H -H -Muhenkan"
    assert play(text, script) == ["A", "B", "F9"]


def test_a_key_held_after_esc_stays_away_from_the_application(
    play: Play, hands: Hands
) -> None:
    """In another window too, until it is released."""
    text = "apps: [{app: testapp, keys: {H: [A, {wait: 1000}, B]}}]"
    text = _with("repeat_while_held: false", text)
    assert play(text, "+H +Escape -Escape") == ["A", "Escape"]
    keymap = hands.board.keymap
    keymap._focus_provider.focus = Focus("notepad", 1, "a", "Class", "/a")
    assert hands.play("+H +H 1000 -H") == []
    assert hands.play("+H -H") == ["H"]


def test_a_list_is_sent_once_for_each_press(play: Play) -> None:
    """Also with ``repeat_while_held: false``."""
    text = _with("repeat_while_held: false", ABC)
    assert play(text, f"+H +H -H +H +H -H {_wait(500)}") == [*"ABCABC"]


@pytest.mark.parametrize("settings", ["", "repeat_while_held: false"])
def test_a_tap_that_waited_comes_after_the_list_before_it(
    play: Play, settings: str
) -> None:
    """It is no repeat, though the key was repeated by the time it was decided."""
    text = _with(
        settings, "keys: {J: [X, {wait: 300}, Y], H: {tap: [A, B], double_tap: F9}}"
    )
    script = f"+J -J +H {_wait(190)} +H {_wait(20)} -H {_wait(500)}"
    assert play(text, script) == ["X", "Y", "A", "B"]


# -- together with other features ---------------------------------------------


@pytest.mark.parametrize("settings", ["", "delay_between_keys: 1000"])
def test_a_macro_keeps_the_order_of_its_keys(
    play: Play, hands: Hands, settings: str
) -> None:
    """A list in it is sent in one go, and no wait is done."""
    text = _with(
        settings, "keys: {H: [A, {wait: 500}, B, C], R: record_macro, P: play_macro}"
    )
    recorded = play(text, "+R -R +H -H +F5 -F5 1000 1000 1000 +R -R")
    assert recorded == ["A", "F5", "B", "C"]
    assert hands.play("+P -P") == ["A", "B", "C", "F5"]
    assert hands.play("1000 1000") == []


def test_an_esc_of_a_macro_ends_no_list(play: Play, hands: Hands) -> None:
    """Only one of the keyboard does."""
    text = "keys: {H: [A, B, C], R: record_macro, P: play_macro}"
    play(text, "+R -R +Escape -Escape +R -R")
    assert hands.play("+H -H +P -P 30 30") == ["A", "Escape", "B", "C"]


def test_the_list_of_key_bindings_shows_and_sends_it(play: Play, hands: Hands) -> None:
    """Without the text, which can be private."""
    play("keys: {H: [Ctrl-A, {wait: 10}, {text: secret}]}", "")
    source = KeyBindingsSource()
    (row,) = source.candidates()
    assert row.display == "Send(Ctrl-A, wait, text)"
    source.on_chosen(row, 0)
    assert hands.board.hook.received == ["Ctrl-A"]
    assert hands.play("10") == ["'secret'"]
