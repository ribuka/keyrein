"""A key that is tapped or holds a layer waits until it is known which one."""

import random
from collections.abc import Callable

import pytest

from desktop_io.action import ThreadedAction
from desktop_io.platform.base import Focus
from desktop_io.vk import get_key_names
from keyhac.platform.fake import FakeImeProvider
from keyrein.stand_aside import StandAside
from tests.keyrein.conftest import (
    INTERRUPTIONS,
    Desktop,
    FakeWindow,
    Hands,
    Keyboard,
    hook_again,
)

Play = Callable[[str, str], list[str]]

HOLD = "hold: {layer: L}"
LAYER = "layers: {L: {keys: {H: Left}}}"
SPACE = f"keys: {{Space: {{tap: Space, {HOLD}}}}}\n{LAYER}"
#: The same with a time longer than that after which a press is no repeat.
SLOW = f"settings: {{tapping_term: 3000}}\n{SPACE}"
#: Assignments: a key that waits, and one that never does.
WAITS = f"Space: {{tap: Space, {HOLD}}}"
OTHER = f"J: {{{HOLD}}}"
#: Two keys that wait, each with a layer of its own.
TWO = """
keys:
  Space: {tap: Space, hold: {layer: L}}
  J: {tap: J, hold: {layer: M}}
layers: {L: {keys: {H: Left}}, M: {keys: {H: Right}}}
"""


@pytest.fixture
def play(keyboard: Callable[[str], Keyboard], hands: Hands) -> Play:
    """Provide a function that loads a file and plays keys.

    Returns:
        Takes the file and the script, and gives what the application got.
    """

    def start(text: str, script: str) -> list[str]:
        """Load the file, and play the script."""
        hands.board = keyboard(text)
        return hands.play(script)

    return start


def _is_at_rest(board: Keyboard) -> bool:
    """Say whether no key is held, for the application or for the engine."""
    keymap = board.keymap
    return not (board.held or keymap._modifier or keymap.hold_wait.is_waiting)


def _go_to(board: Keyboard, app: str) -> None:
    """Put a window of another application in front."""
    board.keymap.window_provider = Desktop(FakeWindow(app, "a"))


# -- the decision -------------------------------------------------------------


@pytest.mark.parametrize(
    ("script", "received"),
    [
        # the examples of the specification
        ("+Space 50 -Space", ["Space"]),
        ("+Space 50 +H 50 -Space -H", ["Space", "H"]),
        ("+Space 50 +H 50 -H -Space", ["Left"]),
        ("+Space 50 +H 151", ["Left"]),
        ("+Space 50 +H 151 +H 30 +H", ["Left"] * 3),
        ("+Space 300 +H", ["Left"]),
        ("+Space 300 -Space", []),
        # the time
        ("+Space 200 -Space", ["Space"]),
        ("+Space 201 -Space", []),
        ("+Space 100 +H 100", []),
        ("+Space 100 +H 101", ["Left"]),
        # the timer is late: the keys tell the time
        ("+Space ~200 -Space", ["Space"]),
        ("+Space ~201 -Space", []),
        ("+Space 50 +H ~150 -Space -H", ["Space", "H"]),
        ("+Space 50 +H ~151 -Space -H", ["Left"]),
        ("+Space ~201 +H", ["Left"]),
        # repeats meanwhile
        ("+Space 150 +Space 50 -Space", ["Space"]),
        ("+Space 150 +Space 51 -Space", []),
        ("+Space 10 +H 90 +H 50 +H 50 -Space -H", ["Space", "H"]),
        # keys pressed before
        ("+X +Space 50 -X 50 -Space", ["X", "Space"]),
        ("+X +Space 50 -X +X 50 -X -Space", ["X", "X"]),
        ("+X +Space 50 -X +H 50 -Space -H", ["X", "Space", "H"]),
        # the layer lasts until the release, which does no tap
        ("+Space +X -X +H -H -Space +H -H", ["X", "Left", "H"]),
        ("+Space +X -X 50 -Space", ["X"]),
        ("+Space +X -X 50 +Space 50 -Space", ["X"]),
    ],
)
def test_the_first_release_or_the_time_decides(
    play: Play, hands: Hands, script: str, received: list[str]
) -> None:
    """Each key gets to the application once, in order."""
    assert play(SPACE, script) == received
    hands.play("-H -X -Space")
    assert _is_at_rest(hands.board)


def test_a_timer_that_is_early_waits_on(play: Play, hands: Hands) -> None:
    """At 200 ms it is still a tap, and one later it is not."""
    play(SPACE, "+Space +H ~200")
    assert hands.ring_early() == []
    assert hands.play("1") == ["Left"]
    assert hands.play("-H -Space +Space ~200") == []
    assert hands.ring_early() == []
    assert hands.play("-Space") == ["Space"]


@pytest.mark.parametrize(("term", "received"), [(300, ["Space"]), (100, [])])
def test_the_time_of_the_key_counts(play: Play, term: int, received: list[str]) -> None:
    """Rather than that of the settings, which is 200 ms."""
    tap = f"tap: Space, {HOLD}, tapping_term: {term}"
    script = "+Space 150 -Space" if term < 200 else "+Space 250 -Space"
    assert play(f"keys: {{Space: {{{tap}}}}}\n{LAYER}", script) == received


@pytest.mark.parametrize("kind", ["button", "wheel"])
def test_the_mouse_decides_for_the_layer(play: Play, hands: Hands, kind: str) -> None:
    """At once, and the release does nothing."""
    assert play(SPACE, "+Space 50 +H") == []
    hands.board.hook.mouse(kind)
    assert hands.board.hook.received == ["Left"]
    assert hands.play("-H 50 -Space") == []


@pytest.mark.parametrize(
    ("script", "received"),
    [("+Space +J", []), ("+Space +J +H", ["H"]), ("+J +Space", [])],
)
def test_the_mouse_decides_for_every_key_that_is_held(
    play: Play, hands: Hands, script: str, received: list[str]
) -> None:
    """Two layers at once are none, and neither key does its tap."""
    play(TWO, script)
    hands.board.hook.mouse()
    assert hands.board.hook.received == received
    assert not hands.board.keymap.hold_wait.is_waiting
    assert hands.play("-Space -J -H") == []


@pytest.mark.parametrize("app", ["notepad", "mstsc"])
def test_a_missed_release_after_the_decision_ends_the_layer(
    play: Play, hands: Hands, app: str
) -> None:
    """The press after more than two seconds is decided anew."""
    assert play(SPACE, "+Space 201 2001 +Space 50 -Space") == ["Space"]
    assert hands.play("+Space 201 2001 +Space 50 +H -H -Space +H -H") == ["Left", "H"]
    hands.play("+Space 201")
    _go_to(hands.board, app)
    hands.play("2001 +Space -Space")
    _go_to(hands.board, "notepad")
    assert hands.play("+H -H") == ["H"]
    assert hands.play("+Space 10 -Space") == ["Space"]


def test_a_missed_release_before_the_decision_holds(play: Play, hands: Hands) -> None:
    """The keys since the first press are for its layer. The second press is new."""
    assert play(SLOW, "+Space 100 +H 2001 +Space") == ["Left"]
    assert hands.play("50 -Space") == ["Space"]
    assert hands.play("-H +Space 100 +Space 2000 +Space 899 -Space") == ["Space"]


def test_the_time_counts_from_the_press_of_a_key_kept_back(play: Play) -> None:
    """J was pressed 100 ms before Space was released."""
    assert play(TWO, "+Space 100 +J 100 -Space 100 -J") == ["Space", "J"]
    assert play(TWO, "+Space 100 +J 100 -Space 101 +H -H -J") == ["Space", "Right"]
    assert play(TWO, "+Space 50 +J 50 -Space 50 +H 10 -H -J") == ["Space", "Right"]
    assert play(TWO, "+Space 50 +J 50 -Space 50 +H 10 -J -H") == ["Space", "J", "H"]


def test_a_key_kept_back_is_handled_even_when_another_fails(
    play: Play, hands: Hands, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The one that fails goes to the application unchanged."""
    play(SPACE, "+Space +X +H")
    keymap = hands.board.keymap
    handle = keymap._on_key_down

    def fail(code: int) -> bool:
        """Fail for X."""
        if code == get_key_names().str_to_vk("X"):
            raise OSError
        return bool(handle(code))

    monkeypatch.setattr(keymap, "_on_key_down", fail)
    assert hands.play("201 -X -H -Space") == ["X", "Left"]


def test_a_key_that_keyrein_sent_stays_with_it(play: Play, hands: Hands) -> None:
    """Passed on by Windows, its repeats and its release could come in another order."""
    play(SPACE, "+Space +X -Space")
    hands.board.hook.clear()
    assert hands.play("+X +X -X") == ["X", "X"]
    assert hands.board.hook.decisions == [True] * 3
    hands.board.hook.clear()
    assert hands.play("+X -X") == ["X"]
    assert hands.board.hook.decisions == [False] * 2


def test_the_window_when_a_key_is_handled_counts(play: Play, hands: Hands) -> None:
    """Not that when it was pressed. The tap and its time are those of the press."""
    text = """
keys: {Space: {tap: Space, hold: {layer: L}}, X: F1}
layers: {L: {keys: {H: Left}}}
apps: [{app: notepad, keys: {X: F2, Space: F3}}]
"""
    play(text, "+Space +X")
    focus = hands.board.keymap._focus_provider
    focus.focus = Focus("notepad", 1, "a", "Class", "/a")
    assert hands.play("-Space -X") == ["Space", "F2"]


# -- keys that do not wait ----------------------------------------------------


@pytest.mark.parametrize(
    ("keys", "script", "received"),
    [
        ("Space: {tap: Space, hold: {layer: L, immediately: true}}", "+Space +H", "Left"),
        (f"Space: {{{HOLD}}}", "+Space +H", "Left"),
        ("RCtrl: {tap: F1}", "+RCtrl +H", "Ctrl-H"),
        # an assignment of the key itself
        (f"{WAITS}, Ctrl-Space: F5", "+LCtrl +Space +H", "F5 Ctrl-Left"),
        (f"RCtrl: {{tap: F2, {HOLD}}}", "+RCtrl +H", "F1 Left"),
        (f"{OTHER}, H: {{tap: F2, {HOLD}}}", "+J +H", "Left"),
        # no tap to do now
        (f"{OTHER}, X: {{tap: X, hold: {{layer: M}}}}", "+J +X +H", "H"),
        (f"{WAITS}, X: {{then: {{C: F5}}}}", "+X -X +Space +H", ""),
        (f"Space: {{tap: {{ime: off}}, {HOLD}}}", "+LShift +Space +H", "Shift-Left"),
        (f"Space: {{tap: {{text: a}}, {HOLD}}}", "+LShift +Space +H", "Shift-Left"),
        (f"Space: {{tap: [A, B], {HOLD}}}", "+LCtrl +Space +H", "Ctrl-Left"),
    ],
)
def test_a_press_that_can_be_nothing_else_does_not_wait(
    play: Play, hands: Hands, keys: str, script: str, received: str
) -> None:
    """The layer works as soon as the next key is pressed."""
    text = (
        f"keys: {{{keys}}}\n"
        "layers: {L: {keys: {H: Left}}, M: {keys: {H: Right}}}\n"
        "apps: [{app: testapp, keys: {RCtrl: F1}}]"
    )
    if "RCtrl: {tap: F1}" in keys:
        text = text.partition("\napps")[0]
    assert play(text, script) == received.split()
    assert not hands.board.keymap.hold_wait.is_waiting
    hands.play(" ".join(f"-{word[1:]}" for word in script.split() if word[0] == "+"))
    assert _is_at_rest(hands.board)


# -- modifiers ----------------------------------------------------------------


@pytest.mark.parametrize("releases", ["-Space -{0}", "-{0} -Space"])
@pytest.mark.parametrize("side", ["L", "R"])
@pytest.mark.parametrize("modifier", ["Shift", "Ctrl", "Alt", "Win"])
def test_a_tap_takes_the_modifiers_along(
    play: Play, hands: Hands, modifier: str, side: str, releases: str
) -> None:
    """Those held at the press, whichever key is released first."""
    key = side + modifier
    script = f"+{key} +Space 50 {releases.format(key)}"
    assert play(SPACE, script) == [f"{modifier}-Space"]
    assert _is_at_rest(hands.board)


def test_a_key_kept_back_takes_the_modifiers_along(play: Play, hands: Hands) -> None:
    """Shift is released before both keys, and still goes with them."""
    text = f"keys: {{A: {{tap: A, {HOLD}}}}}\n{LAYER}"
    assert play(text, "+LShift +A 50 +B 50 -LShift -A -B") == ["Shift-A", "Shift-B"]
    assert hands.play("+A +LShift +B -A -B -LShift") == ["A", "Shift-B"]
    assert _is_at_rest(hands.board)


def test_a_tap_of_an_application_waits_there(play: Play, hands: Hands) -> None:
    """Elsewhere the key has no tap, and holds its layer at once."""
    text = f"""
keys: {{RCtrl: {{{HOLD}}}}}
{LAYER}
apps: [{{app: notepad, keys: {{RCtrl: {{tap: Right}}}}}}]
"""
    assert play(text, "+RCtrl +H") == ["Left"]
    hands.play("-H -RCtrl")
    focus = hands.board.keymap._focus_provider
    focus.focus = Focus("notepad", 1, "a", "Class", "/a")
    assert hands.play("+RCtrl 50 +H 50 -RCtrl -H") == ["Right", "H"]
    assert hands.play("+RCtrl 50 +H 50 -H -RCtrl") == ["Left"]


def test_an_assignment_with_a_modifier_is_sent_as_written(play: Play) -> None:
    """Neither the tap nor the layer has a part in it."""
    text = f"keys: {{Space: {{tap: Space, {HOLD}}}, Ctrl-Space: F5}}\n{LAYER}"
    assert play(text, "+LCtrl +Space 50 -Space -LCtrl") == ["F5"]


def test_a_tap_with_a_modifier_of_its_own_is_sent_as_written(play: Play) -> None:
    """As the taps that do not wait."""
    taps = f"RCtrl: {{tap: F1, {HOLD}}}, Shift-RCtrl: {{tap: F2}}"
    text = f"keys: {{{taps}}}\n{LAYER}"
    assert play(text, "+LShift +RCtrl 50 -RCtrl -LShift +RCtrl -RCtrl") == ["F2", "F1"]


@pytest.mark.parametrize("after", ["-Space -RCtrl", "-RCtrl -Space", "201 -Space -RCtrl"])
def test_a_modifier_held_before_does_no_tap(play: Play, after: str) -> None:
    """Another key was pressed since."""
    keys = f"Space: {{tap: {{text: a}}, {HOLD}}}, RCtrl: {{tap: F1}}"
    assert play(f"keys: {{{keys}}}\n{LAYER}", f"+RCtrl +Space {after}") == []


def test_a_modifier_kept_back_can_be_tapped(play: Play) -> None:
    """By the times it was really pressed and released."""
    text = f"keys: {{Space: {{tap: Space, {HOLD}}}, RCtrl: {{tap: F1}}}}\n{LAYER}"
    assert play(text, "+Space 10 +RCtrl 100 -Space 100 -RCtrl") == ["Space", "F1"]
    assert play(text, "+Space 10 +RCtrl 100 -Space 101 -RCtrl") == ["Space"]


# -- other features -----------------------------------------------------------

DOUBLE_TAP = (
    f"keys: {{Space: {{tap: Space, {HOLD}}}, P: {{tap: End, double_tap: Home}}}}\n"
    f"{LAYER}"
)


def test_the_tap_that_waited_is_done_at_the_press(play: Play, hands: Hands) -> None:
    """Of a key with a double tap, before the wait begins."""
    assert play(DOUBLE_TAP, "+P -P 50 +Space") == ["End"]
    assert hands.play("50 -Space") == ["Space"]


@pytest.mark.parametrize(
    ("script", "received"),
    [
        ("+Space 100 +P 50 -Space -P 149 +P -P", ["Space", "Home"]),
        ("+Space 100 +P 50 -Space -P ~150 +P -P", ["Space", "Home"]),
        ("+Space 100 +P 50 -Space -P ~151 +P -P", ["Space", "End"]),
        ("+Space 100 +P 50 -Space -P 149", ["Space"]),
        ("+Space 100 +P 50 -Space -P 150", ["Space", "End"]),
    ],
)
def test_a_double_tap_goes_by_the_real_times(
    play: Play, hands: Hands, script: str, received: list[str]
) -> None:
    """P was pressed 50 ms before Space was released."""
    assert play(DOUBLE_TAP, script) == received
    hands.play("1000")


@pytest.mark.parametrize("script", ["+Space -Space +C -C", "+Space +C -Space -C"])
def test_a_tap_can_wait_for_a_second_key(play: Play, script: str) -> None:
    """Also for one that was kept back."""
    text = f"keys: {{Space: {{tap: {{then: {{C: F5}}}}, {HOLD}}}}}\n{LAYER}"
    assert play(text, script) == ["F5"]


@pytest.mark.parametrize("term", ["", ", tapping_term: 200"])
def test_the_ime_of_the_window_at_the_press_is_toggled(
    play: Play, hands: Hands, toggled: list[object], term: str
) -> None:
    """Another window can come to the front before the release."""
    play(f"keys: {{Space: {{tap: {{ime: toggle}}, {HOLD}{term}}}}}\n{LAYER}", "")
    first, second = FakeImeProvider(), FakeImeProvider()
    hands.board.keymap.ime_provider = first
    hands.play("+Space")
    hands.board.keymap.ime_provider = second
    hands.play("-Space")
    assert toggled == [first]


LIST = (
    f"keys: {{Space: {{tap: Space, {HOLD}, tapping_term: 1000}}, "
    f"P: [Home, {{wait: 300}}, End]}}\n{LAYER}"
)


def test_a_list_goes_on_while_a_key_waits(play: Play, hands: Hands) -> None:
    """The keys kept back come after."""
    assert play(LIST, "+P -P +Space +X 301") == ["Home", "End"]
    assert hands.play("-Space -X") == ["Space", "X"]


def test_escape_stops_a_list_at_once(play: Play, hands: Hands) -> None:
    """It reaches the application after the decision."""
    assert play(LIST, "+P -P +Space 100 +Escape 500") == ["Home"]
    assert hands.play("-Space -Escape 500") == ["Space", "Escape"]


def test_escape_stops_an_action_at_once(play: Play, hands: Hands) -> None:
    """The application does not get it, as when no key waits."""
    play(LIST, "+Space")
    action = ThreadedAction()
    with action.cancellable():
        assert hands.play("+Escape") == []
        assert action.cancelled()
    assert hands.play("-Escape -Space") == ["Space"]


def test_two_keys_that_wait_can_be_typed_fast(play: Play, hands: Hands) -> None:
    """One after the other, and one within the other."""
    assert play(TWO, "+Space 50 -Space +J 50 -J") == ["Space", "J"]
    assert hands.play("+Space 50 +J 50 -Space 50 -J") == ["Space", "J"]
    assert hands.play("+J 50 +Space 50 -J 50 -Space") == ["J", "Space"]
    # Within a layer, a key has no tap.
    assert hands.play("+Space 50 +J 50 -J 50 -Space") == []


def test_the_keys_kept_back_go_to_a_list_window(play: Play, hands: Hands) -> None:
    """The application under it gets none of them."""
    play(SPACE, "")
    got: list[str] = []
    hands.board.keymap._push_modal_input(lambda key: got.append(str(key)))
    assert hands.play("+Space 50 +X 50 -Space -X") == []
    assert hands.play("+Space 50 +H 50 -H -Space") == []
    assert got == ["D-Space", "D-X", "D-Left"]
    hands.board.keymap._pop_modal_input()


def test_a_tap_of_a_key_with_a_stand_in_works(play: Play) -> None:
    """The engine sees another code for a Windows key that holds a layer."""
    text = f"keys: {{LWin: {{tap: F1, {HOLD}}}}}\n{LAYER}"
    assert play(text, "+LWin 50 -LWin +LWin +H -H -LWin") == ["F1", "Left"]


def test_a_replaced_key_waits(play: Play) -> None:
    """As the key it stands for."""
    text = f"replace: {{CapsLock: Muhenkan}}\nkeys: {{Muhenkan: {{tap: F1, {HOLD}}}}}"
    script = "+CapsLock 50 -CapsLock +CapsLock +H -H -CapsLock"
    assert play(f"{text}\n{LAYER}", script) == ["F1", "Left"]


# -- macros -------------------------------------------------------------------


def _codes(script: str) -> list[tuple[int, bool]]:
    """Write a script as a macro has it."""
    names = get_key_names()
    return [(names.str_to_vk(word[1:]), word[0] == "+") for word in script.split()]


@pytest.mark.parametrize(
    ("script", "recorded"),
    [
        ("+Space 50 -Space", "+Space -Space"),
        ("+Space 50 +H 50 -H -Space", "+Space +H -H -Space"),
        ("+Space 50 +H 50 -Space -H", "+Space -Space +H -H"),
    ],
)
def test_a_macro_has_the_keys_as_they_were_handled(
    play: Play, hands: Hands, script: str, recorded: str
) -> None:
    """Played back, it does the same."""
    play(SPACE, "")
    buffer = hands.board.keymap.replay_buffer
    buffer.start_recording()
    received = hands.play(script)
    buffer.stop_recording()
    assert buffer.seq == _codes(recorded)
    hands.board.hook.received.clear()
    buffer.playback()
    assert hands.board.hook.received == received
    assert _is_at_rest(hands.board)


def test_a_key_thrown_away_is_not_recorded(play: Play, hands: Hands) -> None:
    """Played back, it would do its tap."""
    play(SPACE, "")
    buffer = hands.board.keymap.replay_buffer
    buffer.start_recording()
    hands.play("+Space +X")
    assert hands.board.keymap.configure()
    hands.play("-Space -X +C -C")
    buffer.stop_recording()
    assert buffer.seq == _codes("+C -C")


def test_a_macro_goes_by_the_releases_alone(play: Play, hands: Hands) -> None:
    """However long a key was held, or takes to be played back."""
    play(SPACE, "")
    buffer = hands.board.keymap.replay_buffer
    buffer.start_recording()
    hands.play("+Space 500 -Space")
    buffer.stop_recording()
    for code, down in buffer.seq:
        hands.board.hook.key(code, down, "replay")
        hands.play("500")
    assert hands.board.hook.sent[-2:] == [
        (*event, False) for event in _codes("+Space -Space")
    ]


@pytest.mark.parametrize(
    ("script", "received"),
    [
        ("-Space", []),
        ("+H -H -Space", ["Left"]),
        ("1000 -Space", []),
        ("+H -Space -H", ["Left"]),
    ],
)
def test_a_layer_key_held_over_a_macro_holds_on(
    play: Play, hands: Hands, script: str, received: list[str]
) -> None:
    """The macro ends with a press of it. Any key of the user decides that."""
    text = f"keys: {{Space: {{tap: Space, {HOLD}}}}}\n"
    play(f"{text}layers: {{L: {{keys: {{H: Left, P: play_macro}}}}}}", "")
    hands.board.keymap.replay_buffer.seq = _codes("+C -C")
    assert hands.play("+Space 201 +P") == ["C"]
    assert hands.play("1000 -P") == []
    assert hands.play(script) == received
    assert _is_at_rest(hands.board)
    assert hands.play("+Space 50 -Space") == ["Space"]


def test_a_macro_played_by_a_key_kept_back_comes_after_it(
    play: Play, hands: Hands
) -> None:
    """And before nothing that was pressed earlier."""
    text = f"keys: {{Space: {{tap: Space, {HOLD}}}, P: play_macro}}\n{LAYER}"
    play(text, "")
    hands.board.keymap.replay_buffer.seq = _codes("+Space -Space +C -C")
    received = hands.play("+Space +P +X -Space -P -X")
    assert received == ["Space", "X", "Space", "C"]
    assert _is_at_rest(hands.board)


# -- giving up ----------------------------------------------------------------


@pytest.mark.parametrize("interrupt", INTERRUPTIONS)
@pytest.mark.parametrize("kept", ["", "+X", "+X +H", "-LShift", "+H -LShift +J"])
def test_an_interrupted_wait_does_nothing(
    play: Play, hands: Hands, interrupt: Callable[[Keyboard], None], kept: str
) -> None:
    """Shift, which was pressed before, is still released."""
    play(SLOW, f"+LShift +Space 50 {kept}")
    board = hands.board
    interrupt(board)
    assert hands.play("5000") == []
    assert hands.ring_all() == []
    assert not board.keymap.hold_wait.is_waiting
    if "-LShift" in kept:
        assert board.held == set()
    assert hands.play("-X -H -J -Space -LShift") == []
    assert board.held == set()
    if board.hook.installed and board.keymap._stands_aside is None:
        script = "2001 +X -X +Space 50 -Space +Space +H -H -Space"
        assert hands.play(script) == ["X", "Space", "Left"]


@pytest.mark.parametrize("kind", ["button", "wheel"])
def test_the_mouse_sends_nothing_while_the_dev_keyrein_runs(
    play: Play, hands: Hands, kind: str
) -> None:
    """Also when it is the first to notice."""
    play(SPACE, "+Space +H")
    board = hands.board
    aside = StandAside(board.keymap, board.hook, lambda: True)  # ty: ignore[invalid-argument-type]
    board.keymap._stands_aside = aside.check
    board.hook.received.clear()
    board.hook.mouse(kind)
    assert board.hook.received == []
    assert aside.active
    hands.play("-Space -H")


def test_keys_held_over_a_reload_do_no_tap(play: Play, hands: Hands) -> None:
    """A key thrown away does nothing until its release; Space holds the layer again."""
    play(SPACE, "+Space +X +RCtrl")
    assert hands.board.keymap.configure()
    assert hands.play("+X 30 +X") == []
    assert hands.play("+Space 30 +H -H") == ["Left"]
    assert hands.play("-Space -X -RCtrl +H -H +X -X") == ["H", "X"]
    assert _is_at_rest(hands.board)


# -- missed events ------------------------------------------------------------

MISSED = f"""
keys:
  Space: {{tap: Space, {HOLD}}}
  J: {{tap: J, hold: {{layer: M}}}}
layers: {{L: {{keys: {{H: Left}}}}, M: {{keys: {{H: Right}}}}}}
"""


class _DevRun:
    """A run of the dev keyrein, during which the engine is told of no key."""

    def __init__(self, board: Keyboard) -> None:
        """Start it."""
        self.is_on = True
        self._aside = StandAside(board.keymap, board.hook, lambda: self.is_on)  # ty: ignore[invalid-argument-type]
        board.keymap._stands_aside = self._aside.check
        self._aside.check()

    def end(self, _board: Keyboard) -> None:
        """End it."""
        self.is_on = False
        self._aside.check()


def _take_hook_out(board: Keyboard) -> Callable[[Keyboard], None]:
    """Take out the hook, and give what puts it back."""
    board.hook.uninstall()
    return hook_again


def _run_dev(board: Keyboard) -> Callable[[Keyboard], None]:
    """Start the dev keyrein, and give what ends it."""
    return _DevRun(board).end


#: The keys played before, and the one to look at.
UNDECIDED = [
    ("+Space 50", "Space"),
    ("+Space 50 +X 10", "Space"),
    ("+Space 50 +X 10", "X"),
    ("+Space 50 +H 10", "H"),
    ("+Space 50 +J 10", "J"),
]
DECIDED = [("+Space 10 +X -X", "Space"), ("+Space 201", "Space")]
CASES = [
    *((miss, *case) for miss in (_take_hook_out, _run_dev) for case in UNDECIDED),
    *((_take_hook_out, *case) for case in DECIDED),
]


@pytest.mark.parametrize("meanwhile", ["", "300 "])
@pytest.mark.parametrize(("miss", "before", "key"), CASES)
def test_a_press_after_missed_events_is_a_new_one(
    play: Play,
    hands: Hands,
    miss: Callable,
    before: str,
    key: str,
    meanwhile: str,
) -> None:
    """Within two seconds as well. A key that waits does so anew."""
    play(MISSED, before)
    end = miss(hands.board)
    hands.play(f"{meanwhile}-Space -X -H -J")
    end(hands.board)
    assert hands.play(f"100 +{key} 50 -{key}") == [key]
    assert hands.play("+Space 50 +H 50 -H -Space") == ["Left"]
    assert hands.play("+Space 50 -Space +X -X +H -H") == ["Space", "X", "H"]
    assert _is_at_rest(hands.board)


@pytest.mark.parametrize("is_pressed_again", [False, True])
@pytest.mark.parametrize(("miss", "before", "key"), CASES)
def test_a_release_after_missed_events_does_nothing(
    play: Play,
    hands: Hands,
    miss: Callable,
    before: str,
    key: str,
    is_pressed_again: bool,
) -> None:
    """The application gets it, as it can have the press."""
    play(MISSED, before)
    end = miss(hands.board)
    others = " ".join(f"-{name}" for name in ("Space", "X", "H", "J") if name != key)
    again = f"-{key} +{key}" if is_pressed_again else ""
    hands.play(f"{others} {again}")
    end(hands.board)
    hands.board.released.clear()
    assert hands.play(f"100 -{key}") == []
    assert hands.board.released == [key]
    assert _is_at_rest(hands.board)
    script = "+Space 50 +H 50 -H -Space +Space 50 -Space +X -X +H -H"
    assert hands.play(script) == ["Left", "Space", "X", "H"]


def test_a_stale_release_is_kept_in_order(play: Play, hands: Hands) -> None:
    """It comes while another key waits, and does not decide that."""
    play(MISSED, "+Space 50 +X")
    hook_again(hands.board)
    assert hands.play("+J -X -Space") == []
    assert hands.play("50 -J") == ["J"]
    assert _is_at_rest(hands.board)


def test_a_key_typed_before_and_after_missed_events_is_not_lost(
    play: Play, hands: Hands
) -> None:
    """X counted as held, as its release was missed."""
    assert play(SPACE, "+X") == ["X"]
    hands.board.hook.uninstall()
    hands.play("-X")
    hook_again(hands.board)
    assert hands.play("50 +Space 50 +X 50 -Space -X") == ["Space", "X"]


def test_a_layer_key_pressed_over_the_switch_of_the_hook_is_new(
    play: Play, hands: Hands
) -> None:
    """The console loads the file before it puts the hook back."""
    play(SPACE, "+Space 201")
    board = hands.board
    board.hook.uninstall()
    hands.play("-Space")
    assert board.keymap.configure()
    keymap = board.keymap
    board.hook.install(
        keymap._on_key_event, keymap._on_hook_restored, keymap._on_mouse_event
    )
    assert hands.play("100 +Space 50 -Space") == ["Space"]


def test_a_press_in_remote_desktop_after_missed_events_goes_there(
    play: Play, hands: Hands
) -> None:
    """It is no repeat of the one from before."""
    play(SPACE, "+Space 201")
    hook_again(hands.board)
    _go_to(hands.board, "mstsc")
    assert hands.play("100 +Space -Space") == ["Space"]
    _go_to(hands.board, "notepad")
    assert hands.play("+Space 50 -Space") == ["Space"]


# -- at random ----------------------------------------------------------------

_PAUSES = ("0", "1", "50", "150", "199", "200", "201", "300", "~100", "~201")


def test_keys_typed_at_random_are_neither_lost_nor_swapped(
    play: Play, hands: Hands
) -> None:
    """Five keys are each pressed and released once, in 1000 ways."""
    text = """
keys: {Space: {tap: Space, hold: {layer: L}}, J: {tap: J, hold: {layer: M}}}
layers: {L: {keys: {F12: F11}}, M: {keys: {F12: F11}}}
"""
    play(text, "")
    chance = random.Random(62)
    for _ in range(1000):
        moves = ["Space", "J", "X", "C", "LShift"] * 2
        chance.shuffle(moves)
        words: list[str] = []
        for key in moves:
            is_held = f"+{key}" in words
            words += [f"{'-' if is_held else '+'}{key}", chance.choice(_PAUSES)]
        script = " ".join(words)
        received = [name.split("-")[-1] for name in hands.play(f"{script} 1000")]
        expected = [word[1:] for word in words if word in ("+X", "+C")]
        assert [name for name in received if name in "XC"] == expected, script
        assert _is_at_rest(hands.board), script


class _Fingers:
    """Presses and releases keys at random, of two that wait only one at a time."""

    def __init__(self, chance: random.Random) -> None:
        """Start with no key held."""
        self._chance = chance
        self.held: list[str] = []

    def move(self, count: int, *, allowed: Callable[[str], bool]) -> str:
        """Write a script.

        Args:
            count: How many keys to press or release.
            allowed: Says whether a key can be pressed.

        Returns:
            The script.
        """
        words = []
        for _ in range(count):
            key = self._chance.choice(["Space", "J", "X", "H", "Right", "LShift"])
            other = {"Space": "J", "J": "Space"}.get(key)
            if key in self.held:
                self.held.remove(key)
                words.append(f"-{key}")
            elif other not in self.held and allowed(key):
                self.held.append(key)
                words.append(f"+{key}")
            words.append(self._chance.choice(_PAUSES))
        return " ".join(words)


def test_missed_events_at_random_leave_no_key_held(play: Play, hands: Hands) -> None:
    """In 1000 ways, and a key that is only released does nothing."""
    play(MISSED, "")
    board = hands.board
    chance = random.Random(62)
    for _ in range(1000):
        fingers = _Fingers(chance)
        script = [fingers.move(chance.randrange(1, 8), allowed=lambda _key: True)]
        hands.play(script[0])
        board.hook.uninstall()
        # Of the keys that wait, one pressed only now is not followed (docs/spec).
        known = {*fingers.held, "X", "H", "Right", "LShift"}
        script.append(fingers.move(chance.randrange(8), allowed=known.__contains__))
        hands.play(script[1])
        hook_again(board)
        chance.shuffle(fingers.held)
        for key in fingers.held:
            held = {*board.held}
            assert hands.play(f"-{key} {chance.choice(_PAUSES)}") == [], script
            assert board.held <= held, script
        assert _is_at_rest(board), script
        after = "2001 +X -X +Space 50 -Space +Space +H -H -Space +J 50 -J"
        assert hands.play(after) == ["X", "Space", "Left", "J"], script
