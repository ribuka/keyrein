"""Which presses of a key count as a tap: how long it is held, and who pressed it."""

from collections.abc import Callable

import pytest

from desktop_io.platform.base import Focus
from desktop_io.vk import get_key_names
from keyhac.core.sources import KeyBindingsSource
from keyhac.platform.fake import FakeImeProvider
from tests.keyrein.conftest import Clock, Desktop, FakeWindow, Hands, Keyboard

Start = Callable[[str], Keyboard]

LAYER = """
keys: {Muhenkan: {tap: F1, hold: {layer: Move}}}
layers: {Move: {keys: {H: Left}}}
"""

MACRO_LAYER = """
keys: {Muhenkan: {tap: F1, hold: {layer: M}, hold_immediately: true}, P: play_macro}
layers: {M: {keys: {P: play_macro}}}
"""
MACRO_CTRL = "{RCtrl: {tap: F1}, Ctrl-P: play_macro}"


def _hold(
    board: Keyboard, clock: Clock, key: str, milliseconds: int, repeats: int = 0
) -> list[str]:
    """Hold a key alone for a time.

    Args:
        board: The keyboard.
        clock: The clock to move.
        key: The key.
        milliseconds: How long.
        repeats: How often Windows repeats the press meanwhile, evenly spread.

    Returns:
        What the application got, as `Keyboard.down` gives it.
    """
    start = clock.now
    received = board.down(key)
    for number in range(1, repeats + 1):
        clock.now = start + milliseconds / 1000 * number / (repeats + 1)
        received += board.down(key)
    clock.now = start + milliseconds / 1000
    return received + board.up(key)


# -- the time -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("milliseconds", "repeats", "taps"),
    [(0, 0, 1), (200, 0, 1), (200, 3, 1), (201, 0, 0), (201, 3, 0), (5000, 100, 0)],
)
@pytest.mark.parametrize(
    ("text", "key"),
    [
        (LAYER, "Muhenkan"),
        ("keys: {RCtrl: {tap: F1}}", "RCtrl"),
        ("keys: {LAlt: {tap: F1}}", "LAlt"),
        ("replace: {CapsLock: RCtrl}\nkeys: {RCtrl: {tap: F1}}", "CapsLock"),
        (
            "keys: {RCtrl: {tap: F2}}\napps: [{app: notepad, keys: {RCtrl: {tap: F1}}}]",
            "RCtrl",
        ),
        (f"{LAYER}apps: [{{app: notepad, keys: {{RShift: {{tap: F1}}}}}}]", "RShift"),
    ],
)
def test_a_key_held_too_long_does_no_tap(
    keyboard: Start,
    clock: Clock,
    text: str,
    key: str,
    milliseconds: int,
    repeats: int,
    taps: int,
) -> None:
    """Counted from the first press. No key is left held down either way."""
    board = keyboard(text)
    board.keymap._focus_provider.focus = Focus("notepad", 1, "a", "Class", "/a")
    assert _hold(board, clock, key, milliseconds, repeats) == ["F1"] * taps
    assert board.held == set()


def test_each_press_is_timed_anew(keyboard: Start, clock: Clock) -> None:
    """A long press does not spoil the tap after it."""
    board = keyboard(LAYER)
    assert _hold(board, clock, "Muhenkan", 201) == []
    assert _hold(board, clock, "Muhenkan", 200) == ["F1"]


def test_a_modifier_held_too_long_reaches_windows_as_it_is(
    keyboard: Start, clock: Clock
) -> None:
    """Alt opens the menu then, as without an assignment: no Ctrl goes in between."""
    board = keyboard("keys: {LAlt: {tap: F1}}")
    _hold(board, clock, "LAlt", 201)
    assert board.hook.sent == []
    assert board.released == ["LAlt"]


@pytest.mark.parametrize(("seconds", "received"), [(2.0, []), (2.1, ["F1"])])
def test_a_press_after_a_missed_release_is_timed_anew(
    keyboard: Start, clock: Clock, seconds: float, received: list[str]
) -> None:
    """Up to two seconds after the last press it counts as a repeat of that."""
    board = keyboard(LAYER)
    board.down("Muhenkan")
    clock.now += seconds
    assert board.tap("Muhenkan") == received


def test_the_longest_tap_is_not_lost_to_rounding(keyboard: Start, clock: Clock) -> None:
    """These two times are 200 ms apart, but more as fractions of a millisecond."""
    clock.now = 1048.476000008
    assert _hold(keyboard(LAYER), clock, "Muhenkan", 200) == ["F1"]


def test_a_long_press_is_played_back_as_a_tap(keyboard: Start, clock: Clock) -> None:
    """A macro does not keep how long a key was held, and can be slow to play."""
    board = keyboard(f"settings: {{tapping_term: 1}}\n{LAYER}")
    buffer = board.keymap.replay_buffer
    buffer.start_recording()
    assert _hold(board, clock, "Muhenkan", 1000) == []
    buffer.stop_recording()
    code = get_key_names().str_to_vk("Muhenkan")
    assert buffer.seq == [(code, True), (code, False)]
    board.hook.received.clear()
    for vk, down in buffer.seq:
        board.hook.key(vk, down, "replay")
        clock.now += 0.01
    assert board.hook.received == ["F1"]
    assert _hold(board, clock, "Muhenkan", 2) == []


# -- after a macro ------------------------------------------------------------


def _record(board: Keyboard, *keys: str) -> None:
    """Record a macro of keys tapped one after another."""
    board.keymap.replay_buffer.start_recording()
    for key in keys:
        board.tap(key)
    board.keymap.replay_buffer.stop_recording()


@pytest.mark.parametrize("milliseconds", [50, 201])
@pytest.mark.parametrize("holder_first", [True, False])
@pytest.mark.parametrize(
    ("text", "holder"),
    [
        (MACRO_LAYER, "Muhenkan"),
        (f"keys: {MACRO_CTRL}", "RCtrl"),
        (f"replace: {{CapsLock: RCtrl}}\nkeys: {MACRO_CTRL}", "CapsLock"),
    ],
)
def test_a_key_held_to_play_a_macro_does_no_tap(
    keyboard: Start,
    clock: Clock,
    text: str,
    holder: str,
    holder_first: bool,
    milliseconds: int,
) -> None:
    """The macro ends with a press of the held key, which is not the user's."""
    board = keyboard(text)
    _record(board, "A")
    received = board.down(holder, "P")
    clock.now += milliseconds / 1000
    received += board.up(*((holder, "P") if holder_first else ("P", holder)))
    assert received == ["A"]
    assert board.held == set()


def test_a_tap_in_a_macro_and_one_after_it_both_count(keyboard: Start) -> None:
    """Only a press of the macro with a release of the user is no tap."""
    board = keyboard(MACRO_LAYER)
    _record(board, "Muhenkan")
    assert board.tap("P") == ["F1"]
    assert board.tap("Muhenkan") == ["F1"]


# -- the layer ----------------------------------------------------------------


@pytest.mark.parametrize("milliseconds", [0, 200, 201, 5000])
def test_a_layer_works_from_the_press_to_the_release(
    keyboard: Start, clock: Clock, milliseconds: int
) -> None:
    """It neither waits for the time to pass nor ends then."""
    board = keyboard(
        "keys: {Muhenkan: {tap: F1, hold: {layer: A}, hold_immediately: true}}\n"
        "layers: {A: {keys: {H: Left}}}"
    )
    board.down("Muhenkan")
    clock.now += milliseconds / 1000
    assert board.tap("H") == ["Left"]
    assert board.up("Muhenkan") == []
    assert board.tap("H") == ["H"]


# -- the setting --------------------------------------------------------------


def test_the_time_can_be_set_and_goes_back(keyboard: Start, clock: Clock) -> None:
    """A reload without the line uses the default again."""
    board = keyboard(f"settings: {{tapping_term: 500}}\n{LAYER}")
    assert _hold(board, clock, "Muhenkan", 400) == ["F1"]
    assert board.reload(LAYER)
    assert _hold(board, clock, "Muhenkan", 400) == []


@pytest.mark.parametrize(
    ("settings", "term"),
    [
        ("settings: {}", 200),
        ("settings: {tapping_term: 1}", 1),
        ("settings: {tapping_term: 10000}", 10000),
    ],
)
def test_the_time_is_the_one_written(
    keyboard: Start, clock: Clock, settings: str, term: int
) -> None:
    """Also the shortest and the longest, and 200 when it is left out."""
    board = keyboard(f"{settings}\n{LAYER}")
    assert _hold(board, clock, "Muhenkan", term) == ["F1"]
    assert _hold(board, clock, "Muhenkan", term + 1) == []


# -- the time of one key ------------------------------------------------------

OWN = """
settings: {tapping_term: 200}
replace: {CapsLock: RCtrl}
keys:
  Muhenkan: {tap: F1, hold: {layer: A}, tapping_term: 300}
  Henkan: {tap: F2, hold: {layer: A}, tapping_term: 100}
  Kana: {tap: F3, hold: {layer: B}}
  RCtrl: {tap: F4, tapping_term: 100}
  Shift-RCtrl: {tap: F5, tapping_term: 300}
  LAlt: {tap: F6, tapping_term: 300}
  RAlt: {tap: F7}
layers: {A: {keys: {H: Left}}, B: {keys: {H: Right}}}
apps:
  - app: notepad
    keys:
      LAlt: {tap: F8}
      RAlt: {tap: F9, tapping_term: 100}
"""


@pytest.mark.parametrize(
    ("app", "held", "key", "term", "sent"),
    [
        ("excel", [], "Muhenkan", 300, "F1"),
        ("excel", [], "Henkan", 100, "F2"),
        ("excel", [], "Kana", 200, "F3"),
        ("excel", [], "RCtrl", 100, "F4"),
        ("excel", [], "CapsLock", 100, "F4"),
        ("excel", ["LShift"], "RCtrl", 300, "F5"),
        ("excel", ["LShift"], "CapsLock", 300, "F5"),
        ("excel", [], "LAlt", 300, "F6"),
        ("excel", [], "RAlt", 200, "F7"),
        ("notepad", [], "Muhenkan", 300, "F1"),
        ("notepad", [], "LAlt", 200, "F8"),
        ("notepad", [], "RAlt", 100, "F9"),
    ],
)
def test_each_key_has_the_time_written_for_it(
    keyboard: Start,
    clock: Clock,
    app: str,
    held: list[str],
    key: str,
    term: int,
    sent: str,
) -> None:
    """Or that of the settings. No key is left held down either way."""
    board = keyboard(OWN)
    board.keymap._focus_provider.focus = Focus(app, 1, "a", "Class", "/a")
    board.down(*held)
    assert _hold(board, clock, key, term) == [sent]
    assert _hold(board, clock, key, term + 1) == []
    board.up(*held)
    assert board.held == set()


ACTIONS = {
    "a key": "F5",
    "a key with a modifier": "Ctrl-F5",
    "text": "{text: あ}",
    "a list": "[F5, F6]",
    "ime: on": "{ime: on}",
    "ime: toggle": "{ime: toggle}",
    "then": "{then: {C: F5}}",
    "activate_app": "{activate_app: excel}",
}


@pytest.mark.parametrize("action", ACTIONS.values(), ids=ACTIONS)
@pytest.mark.parametrize(
    ("held", "key", "more"),
    [
        ([], "Muhenkan", ", hold: {layer: A}"),
        ([], "RCtrl", ""),
        ([], "LAlt", ""),
        ([], "LWin", ""),
        (["LAlt"], "RCtrl", ""),
        (["LShift"], "RCtrl", ""),
    ],
)
def test_a_tap_does_the_same_with_a_time_of_its_own(
    keyboard: Start,
    hands: Hands,
    toggled: list[object],
    action: str,
    held: list[str],
    key: str,
    more: str,
) -> None:
    """The application gets the same, and a second key is awaited the same way."""
    outcomes = []
    tap = " ".join([*(f"+{name}" for name in (*held, key)), f"-{key}"])
    tap += "".join(f" -{name}" for name in held) + " 1000"
    modifiers = "".join(f"{name.removeprefix('L')}-" for name in held)
    for term in ("", ", tapping_term: 200"):
        hands.board = keyboard(
            f"keys: {{{modifiers}{key}: {{tap: {action}{more}{term}}}}}\n"
            "layers: {A: {keys: {H: Left}}}"
        )
        hands.board.keymap.ime_provider = FakeImeProvider()
        windows = [FakeWindow(name, "a") for name in ("notepad", "excel")]
        hands.board.keymap.window_provider = Desktop(*windows)
        toggled.clear()
        received = [hands.play(tap), hands.play("+C -C")]
        done = [window.done for window in windows]
        sent = hands.board.hook.sent
        outcomes.append((received, sent, hands.board.released, done, len(toggled)))
    without, with_term = outcomes
    assert with_term == without
    received, _sent, _released, done, toggles = without
    # Not the same for want of doing anything.
    assert received != [[], ["C"]] or any(done) or toggles


@pytest.mark.parametrize("action", ACTIONS.values(), ids=ACTIONS)
def test_the_list_of_key_bindings_shows_a_tap_the_same_with_a_time(
    keyboard: Start, action: str
) -> None:
    """Each row, and what is told of it, also of the second keys."""
    shown = []
    for term in ("", ", tapping_term: 300"):
        keyboard(f"keys: {{RCtrl: {{tap: {action}{term}}}}}")
        source = KeyBindingsSource()
        shown.append(
            [
                (row.display, row.match_text, row.extras["keys"], source.preview(row))
                for row in source.candidates()
            ]
        )
    without, with_term = shown
    assert len(without) == 1
    assert with_term == without


def test_a_tap_with_a_time_can_be_chosen_from_the_list(keyboard: Start) -> None:
    """The key, and the action, are done at once."""
    board = keyboard(
        "keys: {RCtrl: {tap: F5, tapping_term: 1}, "
        "RAlt: {tap: {text: a}, tapping_term: 1}}"
    )
    source = KeyBindingsSource()
    for row in source.candidates():
        source.on_chosen(row, 0)
    assert sorted(board.hook.received) == ["'a'", "F5"]
