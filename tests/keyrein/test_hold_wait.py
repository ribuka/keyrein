"""Whether a key that can hold a layer is tapped or held, and what waits for that."""

import random
from collections.abc import Callable
from types import SimpleNamespace

import pytest

from desktop_io.action import ThreadedAction
from desktop_io.platform.base import Focus
from desktop_io.vk import get_key_names
from tests.keyrein.conftest import INTERRUPTIONS, Clock, Hands, Keyboard, hook_again

Load = Callable[[str], Keyboard]

SPACE = "Space: {tap: Space, hold: {layer: L}}"
OTHER = "Muhenkan: {tap: F1, hold: {layer: M}}"
LAYERS = "layers: {L: {keys: {H: Left}}, M: {keys: {H: Right}}}"


def _file(*keys: str) -> str:
    """Write a file in which Space holds a layer, beside other keys."""
    return f"keys: {{{', '.join((SPACE, *keys))}}}\n{LAYERS}"


ONE = _file()
TWO = _file(OTHER)


@pytest.fixture
def load(keyboard: Load, hands: Hands) -> Load:
    """Provide a function that loads a file. The hands play on that keyboard.

    Returns:
        Takes the file.
    """

    def start(text: str) -> Keyboard:
        """Load the file."""
        hands.board = keyboard(text)
        return hands.board

    return start


def _stand_aside_for_a_while(board: Keyboard) -> None:
    """Start the dev keyrein, which this one has not noticed yet."""
    board.keymap._stands_aside = lambda: True


def _assert_at_rest(board: Keyboard) -> None:
    """Check that no key is held, for the application and for the engine."""
    assert board.held == set()
    assert board.keymap._modifier == 0
    assert not board.keymap.hold_wait.is_waiting


# -- tapped or held -----------------------------------------------------------


@pytest.mark.parametrize(
    ("script", "received"),
    [
        # alone
        ("+Space 50 -Space", ["Space"]),
        ("+Space 200 -Space", ["Space"]),
        ("+Space 201 -Space", []),
        ("+Space 300 -Space", []),
        ("+Space ~201 -Space", []),
        # which one is released first
        ("+Space 50 +H 50 -Space -H", ["Space", "H"]),
        ("+Space 50 +H 50 -H -Space", ["Left"]),
        ("+Space +H -H -Space", ["Left"]),
        ("+Space 50 +A 10 +H 50 -Space -A -H", ["Space", "A", "H"]),
        ("+Space 50 +A 10 +H 50 -A -Space -H", ["A", "Left"]),
        # another key that is held over the time
        ("+Space 50 +H 150", []),
        ("+Space 50 +H 151", ["Left"]),
        ("+Space 50 +H 151 +H +H -H -Space", ["Left"] * 3),
        ("+Space 50 +H 151 -Space -H", ["Left"]),
        ("+Space 201 +H", ["Left"]),
        # a timer that is late changes nothing
        ("+Space ~250 +H", ["Left"]),
        ("+Space 50 +H ~200 -Space -H", ["Left"]),
        ("+Space 50 +H ~150 -Space ~300 -H", ["Space", "H"]),
        # keys that were pressed before
        ("+A 10 +Space 10 -A 10 -Space", ["A", "Space"]),
        ("+A 10 +Space 10 -A 10 +H 10 -Space -H", ["A", "Space", "H"]),
        ("+A 10 +Space 10 -A 10 +A 10 -A -Space", ["A", "A"]),
        # one after another
        ("+Space 50 -Space 10 +Space 50 -Space", ["Space", "Space"]),
        ("+Space 50 -Space 10 +Space 50 +H -H -Space +H -H", ["Space", "Left", "H"]),
        # repeats
        ("+Space 50 +Space 50 +Space 50 -Space", ["Space"]),
        ("+Space 50 +Space 100 +Space 100 +Space -Space", []),
        ("+Space 50 +H -H 20 +Space 20 -Space", ["Left"]),
    ],
)
def test_the_first_release_or_the_time_decides(
    load: Load, hands: Hands, script: str, received: list[str]
) -> None:
    """Counted from when the keys were pressed and released, not handled."""
    board = load(ONE)
    assert hands.play(script) == received
    hands.play("1000 -H -Space")
    _assert_at_rest(board)


def test_a_key_that_is_kept_back_goes_on_repeating(load: Load, hands: Hands) -> None:
    """Also one without an assignment, which Windows would repeat by itself."""
    board = load(ONE)
    assert hands.play("+Space 50 +A 50 -Space") == ["Space", "A"]
    assert hands.play("300 +A 30 +A 30 -A") == ["A", "A"]
    assert board.released == ["Space", "A"]


def test_a_repeat_after_a_long_wait_is_no_new_press(
    load: Load, hands: Hands, toggled: list[object]
) -> None:
    """It would toggle the IME again."""
    board = load(
        f"settings: {{tapping_term: 10000}}\nkeys: {{{SPACE}}}\n"
        "layers: {L: {keys: {H: {ime: toggle}}}}"
    )
    window = SimpleNamespace(for_current_window=lambda: "window")
    board.keymap.ime_provider = window
    hands.play(f"+Space 50 {'+H 1900 ' * 5} +H 451 +H 30 +H 30 -H -Space")
    assert toggled == ["window"]


def test_a_timer_that_is_early_does_not_decide(load: Load, hands: Hands) -> None:
    """One can end a part of a millisecond too soon. The rest is awaited then."""
    load(ONE)
    hands.play("+Space 50 +H 100")
    assert hands.ring_all() == []
    assert hands.play("50") == []
    assert hands.play("1") == ["Left"]
    hands.play("-H -Space")


@pytest.mark.parametrize(
    ("term", "script", "received"),
    [
        (1, "+Space 1 -Space", ["Space"]),
        (1, "+Space 2 +H -Space -H", ["Left"]),
        (300, "+Space 50 +H 250", []),
        (300, "+Space 50 +H 251", ["Left"]),
        # so long that the first repeat after it comes seconds after the press
        (10000, f"+Space 50 {'+H 1900 ' * 5} +H 450", []),
        (10000, f"+Space 50 {'+H 1900 ' * 5} +H 451", ["Left"]),
        (10000, f"{'+Space 1900 ' * 5} +Space 501 +Space 30 +H", ["Left"]),
    ],
)
def test_a_key_can_have_a_time_of_its_own(
    load: Load, hands: Hands, term: int, script: str, received: list[str]
) -> None:
    """From the shortest to the longest."""
    board = load(_file().replace("hold:", f"tapping_term: {term}, hold:"))
    assert hands.play(script) == received
    hands.play("-H -Space")
    _assert_at_rest(board)


@pytest.mark.parametrize("kind", ["button", "wheel"])
@pytest.mark.parametrize(
    ("before", "after", "received"),
    [
        ("+Space 50", "+H -H -Space", ["Left"]),
        ("+Space 50", "-Space", []),
        ("+Space 50 +H 50", "-Space -H", ["Left"]),
        # both layers are held then, and neither works
        ("+Space 10 +Muhenkan 10", "+H -H -Muhenkan -Space", ["H"]),
        ("+Space 10 +Muhenkan 10", "-Space -Muhenkan", []),
        ("+Space 10 +Muhenkan 10 -Space 10", "+H -H -Muhenkan", ["Space", "Right"]),
    ],
)
def test_the_keys_held_for_the_mouse_are_not_tapped(
    load: Load,
    hands: Hands,
    kind: str,
    before: str,
    after: str,
    received: list[str],
) -> None:
    """The layer holds from the click on."""
    board = load(TWO)
    got = hands.play(before)
    board.hook.received.clear()
    board.hook.mouse(kind)
    got += board.hook.received
    assert not board.keymap.hold_wait.is_waiting
    assert got + hands.play(after) == received
    _assert_at_rest(board)


@pytest.mark.parametrize(
    ("script", "received"),
    [
        ("+Space 50 +H 50 -Space -H", ["Space", "H"]),
        ("+Space 50 -Space", ["Space"]),
        ("+Space 50 +H 50 -H -Space", ["Left"]),
        ("+Space 201 +H -H -Space", ["Left"]),
    ],
)
def test_a_press_after_a_missed_release_starts_anew(
    load: Load, hands: Hands, script: str, received: list[str]
) -> None:
    """The layer that is still held for the engine ends then."""
    board = load(ONE)
    hands.play("+Space 300 2001")
    assert hands.play(script) == received
    _assert_at_rest(board)


def test_a_press_after_a_missed_release_starts_anew_while_the_first_waits(
    load: Load, hands: Hands
) -> None:
    """The release is of the second press. Nothing stays held."""
    board = load(f"settings: {{tapping_term: 3000}}\n{ONE}")
    assert hands.play("+Space 2100 +Space 50 -Space") == ["Space"]
    _assert_at_rest(board)
    assert hands.play("5000 +H -H") == ["H"]


# -- more than one that waits -------------------------------------------------


@pytest.mark.parametrize(
    ("script", "received"),
    [
        ("+Space 20 +Muhenkan 20 -Space 20 -Muhenkan", ["Space", "F1"]),
        ("+Space 20 +Muhenkan 20 +A 20 -Space 20 -Muhenkan -A", ["Space", "F1", "A"]),
        # the second one is timed from its own press
        ("+Space 20 +Muhenkan 100 -Space 100 -Muhenkan", ["Space", "F1"]),
        ("+Space 20 +Muhenkan 100 -Space 101 -Muhenkan", ["Space"]),
        ("+Space 20 +Muhenkan 100 -Space 101 +H -H -Muhenkan", ["Space", "Right"]),
        ("+Space 20 +Muhenkan 20 +H 20 -Space 20 -H -Muhenkan", ["Space", "Right"]),
        # in another layer, a tap does nothing
        ("+Space 20 +Muhenkan 20 -Muhenkan -Space", []),
    ],
)
def test_the_second_key_waits_after_the_first(
    load: Load, hands: Hands, script: str, received: list[str]
) -> None:
    """What came after it stays back for as long."""
    board = load(TWO)
    assert hands.play(script) == received
    _assert_at_rest(board)


def test_no_key_is_lost_or_moved_and_none_stays_held(load: Load, hands: Hands) -> None:
    """However the presses and releases of five keys are mixed.

    The two keys that type get through in the order of their presses, whatever the
    others come to.
    """
    text = "keys: {%s, %s}\nlayers: {L: {keys: {X: Y}}, M: {keys: {X: Y}}}"
    board = load(text % (SPACE, OTHER))
    chance = random.Random(62)
    keys = ["Space", "Muhenkan", "LShift", "A", "B"]
    for _ in range(1000):
        order = chance.sample(keys * 2, 10)
        seen: set[str] = set()
        script = []
        for key in order:
            script.append(f"{'-' if key in seen else '+'}{key}")
            script.append(f"{chance.choice(['', '~'])}{chance.choice([0, 20, 90, 210])}")
            seen.add(key)
        received = hands.play(" ".join(script)) + hands.play("3000")
        typed = [key[-1] for key in received if key[-2:] in ("A", "B", "-A", "-B")]
        assert typed == [key for key in dict.fromkeys(order) if key in ("A", "B")]
        _assert_at_rest(board)


# -- keys that do not wait ----------------------------------------------------


@pytest.mark.parametrize(
    ("text", "before", "after", "received"),
    [
        (
            ONE.replace("hold:", "hold_immediately: true, hold:"),
            "+Space +H",
            "-Space -H",
            ["Left"],
        ),
        (ONE.replace("tap: Space, ", ""), "+Space +H", "-Space -H", ["Left"]),
        (_file("RCtrl: {tap: F1}"), "+RCtrl +H", "-RCtrl -H", ["Ctrl-H"]),
        # the press does something itself
        (
            _file("Ctrl-Space: F5"),
            "+LCtrl +Space +H",
            "-Space -H -LCtrl",
            ["F5", "Ctrl-Left"],
        ),
        # no tap could come of it
        (
            ONE.replace("tap: Space", "tap: {text: a}"),
            "+LShift +Space +H",
            "-Space -H -LShift",
            ["Shift-Left"],
        ),
        (TWO, "+Space 201 +Muhenkan +H", "-Muhenkan -H -Space", ["H"]),
        (_file("X: {then: {C: D}}"), "+X -X +Space +H", "-Space -H", []),
    ],
)
def test_nothing_waits_where_it_is_clear(
    load: Load,
    hands: Hands,
    text: str,
    before: str,
    after: str,
    received: list[str],
) -> None:
    """The next key works as it is pressed, and no tap follows."""
    board = load(text)
    assert hands.play(before) == received
    assert hands.play(after) == []
    _assert_at_rest(board)


# -- with modifiers -----------------------------------------------------------


@pytest.mark.parametrize("name", ["Shift", "Ctrl", "Alt", "Win"])
@pytest.mark.parametrize("side", ["L", "R"])
@pytest.mark.parametrize("script", ["-Space 20 -{}", "-{} 20 -Space"])
@pytest.mark.parametrize("more", ["", ", tapping_term: 200"])
def test_a_tap_that_types_takes_the_modifiers_held(
    load: Load, hands: Hands, name: str, side: str, script: str, more: str
) -> None:
    """Whichever is released first."""
    board = load(_file().replace("tap: Space", f"tap: Space{more}"))
    key = side + name
    assert hands.play(f"+{key} 20 +Space 20 {script.format(key)}") == [f"{name}-Space"]
    assert not set(board.released) - {key, "Space"}
    _assert_at_rest(board)


@pytest.mark.parametrize("term", [100, 300])
def test_the_time_of_the_key_counts_with_a_modifier_as_well(
    load: Load, hands: Hands, term: int
) -> None:
    """Not that of the settings."""
    load(_file().replace("hold:", f"tapping_term: {term}, hold:"))
    for held, received in ((term, ["Shift-Space"]), (term + 1, [])):
        assert hands.play(f"+LShift +Space {held} -Space -LShift") == received


def test_capital_letters_stay_capital(load: Load, hands: Hands) -> None:
    """Shift is often released before the last letter is."""
    board = load(f"keys: {{A: {{tap: A, hold: {{layer: L}}}}}}\n{LAYERS}")
    script = "+LShift 20 +A 20 +B 20 -LShift 20 -A 20 -B"
    assert hands.play(script) == ["Shift-A", "Shift-B"]
    _assert_at_rest(board)


@pytest.mark.parametrize(
    ("text", "received"),
    [
        (_file("Ctrl-Space: F5"), ["F5"]),
        (ONE.replace("tap: Space", "tap: {text: a}"), []),
        (ONE.replace("tap: Space", "tap: [A, B]"), []),
        (ONE.replace("hold:", "hold_immediately: true, hold:"), []),
    ],
)
def test_other_taps_are_not_done_with_a_modifier(
    load: Load, hands: Hands, text: str, received: list[str]
) -> None:
    """An assignment for both keys works instead, and else nothing does."""
    board = load(text)
    assert hands.play("+LCtrl +Space 20 -Space -LCtrl 1000") == received
    _assert_at_rest(board)


def test_a_modifier_tapped_around_the_key_does_no_tap(load: Load, hands: Hands) -> None:
    """Also when its release is the next event."""
    board = load(_file("RCtrl: {tap: F5}"))
    assert hands.play("+RCtrl 20 +Space 20 -RCtrl 20 -Space") == ["Ctrl-Space"]
    _assert_at_rest(board)


# -- what else waits, or is going on ------------------------------------------


@pytest.mark.parametrize(
    ("script", "received"),
    [
        # the key ends the wait for a second tap at once
        ("+P 20 -P 20 +Space", ["End"]),
        ("+P 20 -P 20 +Space 20 -Space", ["End", "Space"]),
        # taps are counted from when they were done
        ("+Space 20 +P 20 -P 20 +P 20 -Space -P", ["PageDown"]),
        ("+Space 20 +P 20 -Space -P 170 +P -P", ["Space", "Home"]),
        ("+Space 20 +P 20 -Space -P 190 +P -P 300", ["Space", "End", "End"]),
    ],
)
def test_two_taps_are_told_from_one_as_ever(
    load: Load, hands: Hands, script: str, received: list[str]
) -> None:
    """In the layer and outside of it."""
    board = load(
        f"keys: {{{SPACE}, P: {{tap: End, double_tap: Home}}}}\n"
        "layers: {L: {keys: {P: {tap: PageUp, double_tap: PageDown}}}}"
    )
    assert hands.play(script) == received
    hands.play("-Space 1000")
    _assert_at_rest(board)


def test_a_tap_can_wait_for_a_second_key(load: Load, hands: Hands) -> None:
    """The key that was kept back is that one."""
    board = load(ONE.replace("tap: Space", "tap: {then: {C: D}}"))
    assert hands.play("+Space 20 +C 20 -Space -C +C -C") == ["D", "C"]
    _assert_at_rest(board)


def test_the_ime_of_the_window_at_the_press_is_toggled(
    load: Load, hands: Hands, toggled: list[object]
) -> None:
    """Another window can have the focus when it is clear that the key is tapped."""
    board = load(ONE.replace("tap: Space", "tap: {ime: toggle}"))
    window = "first"
    board.keymap.ime_provider = SimpleNamespace(for_current_window=lambda: window)
    hands.play("+Space 20 +A 20")
    window = "second"
    hands.play("-Space -A")
    assert toggled == ["first"]


def test_a_key_is_looked_up_where_it_is_handled(load: Load, hands: Hands) -> None:
    """The tap is that of the window at the press, a key kept back is not."""
    app = "app: notepad, keys: {RCtrl: {tap: F2}, A: F4}"
    board = load(
        f"keys: {{RCtrl: {{tap: F1, hold: {{layer: L}}}}, A: F3}}\n{LAYERS}\n"
        f"apps: [{{{app}}}]"
    )
    hands.play("+RCtrl 20 +A 20")
    board.keymap._focus_provider.focus = Focus("notepad", 1, "a", "Class", "/a")
    assert hands.play("-RCtrl -A") == ["F1", "F4"]
    assert hands.play("+RCtrl 20 -RCtrl") == ["F2"]


LIST = _file("X: [A, B, C]")


@pytest.mark.parametrize(
    ("script", "received"),
    [
        ("+X -X 10 +Space 20 30 30 -Space", ["A", "B", "C", "Space"]),
        ("+X -X 10 +Space 10 +Escape 100", ["A"]),
        ("+X -X 10 +Space 10 +Escape 100 -Space -Escape", ["A", "Space", "Escape"]),
    ],
)
def test_a_list_goes_on_until_escape(
    load: Load, hands: Hands, script: str, received: list[str]
) -> None:
    """Esc ends it at once, though it gets to the application later."""
    board = load(LIST)
    assert hands.play(script) == received
    hands.play("-Space -Escape")
    _assert_at_rest(board)


def test_escape_that_stops_an_action_is_not_kept(
    load: Load, hands: Hands, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It stops it at once, and never gets to the application."""
    load(ONE)
    monkeypatch.setattr(ThreadedAction, "cancel_all", lambda: True)
    assert hands.play("+Space 20 +Escape 20 -Escape 20 -Space") == ["Space"]


@pytest.mark.parametrize(
    ("script", "received"),
    [
        ("+Space 20 +A 20 -Space -A", ["Space", "A"]),
        ("+Space 20 +H 20 -H -Space", ["Left"]),
    ],
)
def test_a_window_that_takes_the_keys_gets_them_in_order(
    load: Load, hands: Hands, script: str, received: list[str]
) -> None:
    """Such as a list to choose from. The application gets nothing."""
    board = load(ONE)
    seen: list[str] = []
    board.keymap._push_modal_input(lambda key: seen.append(str(key)))
    assert hands.play(script) == []
    assert [key.removeprefix("D-") for key in seen] == received


def test_the_keys_behind_one_that_fails_are_handled(
    load: Load, hands: Hands, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An application that does not answer costs one key at most."""
    board = load(ONE)
    provider = board.keymap._focus_provider
    hands.play("+Space 20 +A 20 +B 20")
    ask = provider.get_focus

    def fail_once() -> None:
        """Fail, and answer from then on."""
        monkeypatch.setattr(provider, "get_focus", ask)
        raise OSError("no answer")

    monkeypatch.setattr(provider, "get_focus", fail_once)
    assert hands.play("-Space -A -B") == ["Space", "B"]
    _assert_at_rest(board)


# -- macros -------------------------------------------------------------------


def _record(board: Keyboard, hands: Hands, script: str) -> list[str]:
    """Record what is played.

    Returns:
        What was recorded: ``+`` or ``-``, and the key.
    """
    buffer = board.keymap.replay_buffer
    buffer.start_recording()
    hands.play(script)
    buffer.stop_recording()
    names = get_key_names()
    return [f"{'+' if down else '-'}{names.vk_to_str(vk)}" for vk, down in buffer.seq]


@pytest.mark.parametrize(
    ("script", "recorded", "received"),
    [
        (
            "+Space 20 +H 20 -Space -H",
            ["+Space", "-Space", "+H", "-H"],
            ["Space", "H"],
        ),
        ("+Space 20 +H 20 -H -Space", ["+Space", "+H", "-H", "-Space"], ["Left"]),
        # the time is not kept
        ("+Space 300 -Space", ["+Space", "-Space"], ["Space"]),
        (
            "+Space 300 +H 20 -Space -H",
            ["+Space", "+H", "-Space", "-H"],
            ["Space", "H"],
        ),
    ],
)
def test_a_macro_goes_by_the_order_alone(
    load: Load,
    hands: Hands,
    clock: Clock,
    script: str,
    recorded: list[str],
    received: list[str],
) -> None:
    """The keys are recorded as they were handled, and can be slow to play."""
    board = load(ONE)
    assert _record(board, hands, script) == recorded
    board.hook.received.clear()
    for vk, down in board.keymap.replay_buffer.seq:
        board.hook.key(vk, down, "replay")
        clock.now += 0.3
    assert board.hook.received == received
    _assert_at_rest(board)


@pytest.mark.parametrize(
    ("script", "received"),
    [
        ("+H -H -P -Space", ["Left"]),
        ("-P +H", ["Left"]),
        ("-Space -P", []),
        ("-P -Space", []),
        ("20 -Space 20 -P", []),
        ("+P", ["A"]),
    ],
)
def test_the_layer_goes_on_after_a_macro(
    load: Load, hands: Hands, script: str, received: list[str]
) -> None:
    """The macro ends with a press of the key that holds it, which does not wait."""
    board = load(f"keys: {{{SPACE}}}\nlayers: {{L: {{keys: {{H: Left, P: play_macro}}}}}}")
    _record(board, hands, "+A -A")
    assert hands.play("+Space 300 +P") == ["A"]
    assert hands.play(script) == received
    hands.play("-H -P -Space")
    _assert_at_rest(board)


# -- giving up ----------------------------------------------------------------


@pytest.mark.parametrize("interrupt", INTERRUPTIONS)
def test_what_was_kept_back_does_not_come_later(
    load: Load, hands: Hands, interrupt: Callable[[Keyboard], None]
) -> None:
    """A key could do something else by then. Shift does not stay held."""
    board = load(ONE)
    assert hands.play("+LShift 20 +Space 20 +H 20 -LShift 20") == []
    board.hook.received.clear()
    interrupt(board)
    assert board.hook.received == []
    assert hands.play("1000") == []
    assert board.held == set()
    assert board.keymap._modifier == 0
    assert hands.play("-H -Space +H -H") == ["H"]
    _assert_at_rest(board)


def test_a_key_that_was_given_up_stays_so_until_it_is_released(
    load: Load, hands: Hands
) -> None:
    """Windows goes on repeating it."""
    board = load(ONE)
    hands.play("+Space 20 +H 20")
    assert board.keymap.configure()
    assert hands.play("+H 30 +H 30 -H -Space") == []
    assert hands.play("+H -H +Space 20 -Space") == ["H", "Space"]


@pytest.mark.parametrize("script", ["+Space 20", "+Space 20 +H 20 -H"])
def test_a_key_is_not_tapped_after_the_wait_was_given_up(
    load: Load, hands: Hands, script: str
) -> None:
    """Nor when it goes on repeating."""
    board = load(ONE)
    hands.play(script)
    board.keymap.configure()
    assert hands.play("+Space 20 +Space 20 -Space") == []
    _assert_at_rest(board)


@pytest.mark.parametrize("missed", [hook_again, _stand_aside_for_a_while])
def test_the_first_press_counts_after_releases_were_missed(
    load: Load, hands: Hands, missed: Callable[[Keyboard], None]
) -> None:
    """Without a release, a press looks like a repeat of one that was given up."""
    board = load(ONE)
    hands.play("+Space 20 +H 20")
    missed(board)
    hands.play("300")
    board.keymap._stands_aside = None
    assert hands.play("+H -H") == ["H"]
    assert hands.play("+Space 20 -Space") == ["Space"]
    assert hands.play("+Space 20 +H -H -Space") == ["Left"]
    _assert_at_rest(board)


@pytest.mark.parametrize("held", ["+Space 50 +H 50 -H", "+Space 1001"])
def test_a_key_that_was_held_waits_anew_after_releases_were_missed(
    load: Load, hands: Hands, held: str
) -> None:
    """It is no longer the press that was found to be held."""
    board = load(f"settings: {{tapping_term: 1000}}\n{ONE}")
    hands.play(held)
    hook_again(board)
    assert hands.play("100 +Space 50 -Space") == ["Space"]
    assert hands.play("+Space 50 +H -H -Space") == ["Left"]
    _assert_at_rest(board)


@pytest.mark.parametrize("missed", [hook_again, _stand_aside_for_a_while])
@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("+Space 20", "-Space"),
        ("+Space 20 +H 20", "-H -Space"),
        ("+Space 20 +H 20", "-Space -H"),
        ("+Space 20 +H -H", "-Space"),
        ("+Space 201", "-Space"),
        ("+Space 201 +H", "-H -Space"),
    ],
)
def test_a_release_alone_does_nothing_after_releases_were_missed(
    load: Load,
    hands: Hands,
    missed: Callable[[Keyboard], None],
    before: str,
    after: str,
) -> None:
    """The key was held all the time. A press after that is as any other."""
    board = load(ONE)
    hands.play(before)
    missed(board)
    hands.play("300")
    board.keymap._stands_aside = None
    assert hands.play(after) == []
    assert hands.play("+Space 20 -Space +H -H") == ["Space", "H"]
    _assert_at_rest(board)


@pytest.mark.parametrize("missed", [hook_again, _stand_aside_for_a_while])
@pytest.mark.parametrize("key", ["Right", "H", "Muhenkan"])
def test_a_release_reaches_the_application_after_presses_were_missed(
    load: Load, hands: Hands, missed: Callable[[Keyboard], None], key: str
) -> None:
    """It got the press itself while the hook was out, and would keep the key held."""
    board = load(TWO)
    hands.play(f"+Space 20 +{key} 20")
    missed(board)
    hands.play("300")
    board.keymap._stands_aside = None
    board.hook.released.clear()
    hands.play(f"-{key} -Space")
    assert board.released == [key, "Space"]
    _assert_at_rest(board)


def test_another_key_is_kept_back_after_its_release_was_missed(
    load: Load, hands: Hands
) -> None:
    """Its press is no repeat, which would be dropped."""
    board = load(ONE)
    hands.play("+A 20")
    hook_again(board)
    assert hands.play("300 +Space 20 +A 20 -Space -A") == ["Space", "A"]
    _assert_at_rest(board)


def test_the_mouse_does_not_send_what_the_dev_keyrein_is_to_handle(
    load: Load, hands: Hands
) -> None:
    """It handles the keys from its start on."""
    board = load(ONE)
    hands.play("+Space 20 +H 20")
    _stand_aside_for_a_while(board)
    board.hook.received.clear()
    board.hook.mouse("wheel")
    assert board.hook.received == []
    assert not board.keymap.hold_wait.is_waiting
