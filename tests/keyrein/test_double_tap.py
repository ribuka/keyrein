"""A key tapped twice does one thing, and tapped once another."""

import queue
import threading
from collections.abc import Callable
from types import SimpleNamespace

import pytest

from desktop_io.platform.base import Focus
from desktop_io.vk import get_key_names
from keyhac.core.sources import KeyBindingsSource
from keyhac.platform.fake import FakeImeProvider
from keyrein import double_tap, toggle_ime
from keyrein.stand_aside import StandAside
from tests.keyrein.conftest import Clock, Keyboard

Start = Callable[[str], Keyboard]

BOTH = "{tap: End, double_tap: Home}"
HOLDER = "Muhenkan: {tap: F1, hold: {layer: A}}"
LAYER = f"keys: {{{HOLDER}}}\nlayers: {{A: {{keys: {{P: {BOTH}}}}}}}"

#: By where the assignment is written: the file, and the key to hold for it.
PLACES = {
    "keys": (f"keys: {{P: {BOTH}}}", None),
    "keys with a modifier": (f"keys: {{Shift-P: {BOTH}}}", "LShift"),
    "layers": (LAYER, "Muhenkan"),
    "keys of apps": (
        f"keys: {{P: F9}}\napps: [{{app: notepad, keys: {{P: {BOTH}}}}}]",
        None,
    ),
    "layers of apps": (
        (f"keys: {{{HOLDER}}}\nlayers: {{A: {{keys: {{P: F9}}}}}}\n"
        f"apps: [{{app: notepad, layers: {{A: {{keys: {{P: {BOTH}}}}}}}}}]"),
        "Muhenkan",
    ),
}


class _Timer:
    """A `threading.Timer` that waits for the test's clock."""

    daemon = False

    def __init__(self, clock: Clock, seconds: float, function: Callable) -> None:
        """Keep what to call, and when from now."""
        self.due = clock.now + seconds
        self.function = function
        self.waits = False

    def start(self) -> None:
        """Begin to wait."""
        self.waits = True

    def cancel(self) -> None:
        """End the wait."""
        self.waits = False


class Hands:
    """Plays keys on a keyboard, at the times that are written."""

    def __init__(self, clock: Clock) -> None:
        """Start without a keyboard.

        Args:
            clock: The clock to move.
        """
        self._clock = clock
        self._timers: list[_Timer] = []
        self.board: Keyboard

    def timer(self, seconds: float, function: Callable) -> _Timer:
        """Make a timer in place of `threading.Timer`."""
        self._timers.append(_Timer(self._clock, seconds, function))
        return self._timers[-1]

    def play(self, script: str) -> list[str]:
        """Press and release keys, and let time pass.

        Args:
            script: Words such as ``+P`` for a press, ``-P`` for a release, ``50``
                for 50 ms, and ``~50`` for 50 ms in which the timers are late.

        Returns:
            What the application got, as `Keyboard.down` gives it.
        """
        received = []
        for word in script.split():
            self.board.hook.received.clear()
            if word[0] in "+-":
                code = get_key_names().str_to_vk(word[1:])
                self.board.hook.key(code, word[0] == "+")
            else:
                self._clock.now += int(word.removeprefix("~")) / 1000
                if word[0] != "~":
                    self._ring()
            received += self.board.hook.received
        return received

    def _ring(self) -> None:
        """Call what is due."""
        # A nanosecond of leeway: the times are sums of fractions.
        now = self._clock.now + 1e-9
        for timer in [each for each in self._timers if each.waits and each.due <= now]:
            timer.waits = False
            timer.function()

    def ring_all(self) -> list[str]:
        """Call every timer there was, as if it was cancelled too late.

        Returns:
            What the application got.
        """
        self.board.hook.received.clear()
        for timer in self._timers:
            timer.function()
        return list(self.board.hook.received)


@pytest.fixture
def hands(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> Hands:
    """Provide hands that also move the timers of the module under test.

    Returns:
        The hands, to be given a keyboard.
    """
    made = Hands(clock)
    monkeypatch.setattr(double_tap, "threading", SimpleNamespace(Timer=made.timer))
    return made


@pytest.fixture
def play(keyboard: Start, hands: Hands) -> Callable[[str, str], list[str]]:
    """Provide a function that loads a file and plays keys.

    Returns:
        Takes the file and the script, and gives what the application got.
    """

    def start(text: str, script: str) -> list[str]:
        """Load the file, and play the script."""
        hands.board = keyboard(text)
        return hands.play(script)

    return start


def _go_to(board: Keyboard, app: str) -> None:
    """Put another window in front."""
    board.keymap._focus_provider.focus = Focus(app, 1, "a", "Class", "/a")


# -- the requirement ----------------------------------------------------------

PRINT_SCREEN = (
    f"keys: {{{HOLDER}}}\nlayers: {{A: {{keys: {{P: {{double_tap: PrintScreen}}}}}}}}"
)


@pytest.mark.parametrize(
    ("script", "received"),
    [
        ("+P 50 -P 50 +P 50 -P", ["PrintScreen"]),
        ("+P 50 -P", []),
        ("+P 500 +P 30 +P 30 +P -P", []),
        ("+P 50 +P 50 +P 50 +P -P", []),
    ],
)
def test_two_taps_in_a_layer_print_the_screen(
    play: Callable, hands: Hands, script: str, received: list[str]
) -> None:
    """R04. One tap, or a key held down, does nothing, and nor does the layer key."""
    assert play(PRINT_SCREEN, f"+Muhenkan {script} -Muhenkan 1000") == received
    if not received:
        assert hands.board.released == []


# -- one tap or two -----------------------------------------------------------


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize(
    ("script", "received"),
    [
        # twice, up to the last moment
        ("+P 50 -P 50 +P 50 -P 1000", ["Home"]),
        ("+P -P ~200 +P -P 1000", ["Home"]),
        # once
        ("+P 50 -P 149", []),
        ("+P 50 -P 150", ["End"]),
        ("+P 50 -P 1000", ["End"]),
        # twice, but too slowly, whether the timer was in time or not
        ("+P -P 201 +P -P 1000", ["End", "End"]),
        ("+P -P ~201 +P -P 1000", ["End", "End"]),
        ("+P -P ~201 +P -P 100 +P -P 1000", ["End", "Home"]),
        # another key
        ("+P -P 50 +F5 -F5 1000", ["End", "F5"]),
        ("+P 50 +F5 -F5 -P 1000", ["End", "F5"]),
        ("+P -P 50 +F5 -F5 50 +P -P 1000", ["End", "F5", "End"]),
        # more often
        ("+P -P 50 +P -P 50 +P -P 1000", ["Home", "End"]),
        ("+P -P 50 +P -P 50 +P -P 50 +P -P 1000", ["Home", "Home"]),
        # held down
        ("+P 100 +P 50 +P 50 +P 30 +P 1000 -P 1000", ["End"] * 3),
        ("+P -P 50 +P 100 +P 100 +P 100 +P -P 1000", ["Home"] * 4),
    ],
)
def test_one_tap_is_told_from_two(
    play: Callable, hands: Hands, place: str, script: str, received: list[str]
) -> None:
    """Wherever it is written. No key is left held down."""
    text, holder = PLACES[place]
    if holder == "LShift":
        received = [key.replace("F5", "Shift-F5") for key in received]
    play(text, "")
    _go_to(hands.board, "notepad")
    assert hands.play(f"+{holder}" if holder else "") == []
    assert hands.play(script) == received
    assert hands.play(f"-{holder}" if holder else "") == []
    assert hands.board.held == set()


def test_the_time_is_that_of_the_settings(play: Callable) -> None:
    """The same as for a tap alone."""
    text = f"settings: {{tapping_term: 500}}\nkeys: {{P: {BOTH}}}"
    assert play(text, "+P -P 499 +P -P 499") == ["Home"]


def test_a_timer_that_comes_too_late_does_nothing(play: Callable, hands: Hands) -> None:
    """Its wait is over, and another one can be on."""
    assert play(f"keys: {{P: {BOTH}}}", "+P -P 50 +P -P 50 +P -P") == ["Home"]
    first, _second = hands._timers
    first.function()
    assert hands.play("199") == []
    assert hands.play("1") == ["End"]


def test_the_time_passes_on_a_real_timer(keyboard: Start) -> None:
    """The tap is done on the main thread, not on that of the timer."""
    board = keyboard(f"settings: {{tapping_term: 1}}\nkeys: {{P: {BOTH}}}")
    handed: queue.Queue[tuple[Callable[[], None], int]] = queue.Queue()
    board.keymap._set_main_thread_dispatcher(
        lambda callback: handed.put((callback, threading.get_ident()))
    )
    assert board.tap("P") == []
    callback, thread = handed.get(timeout=10)
    assert thread != threading.get_ident()
    assert board.hook.received == []
    callback()
    assert board.hook.received == ["End"]


# -- what ends the wait -------------------------------------------------------


@pytest.mark.parametrize("script", ["+F -F", "+F +F -F"])
def test_an_unassigned_key_is_sent_again_after_the_tap(
    play: Callable, hands: Hands, script: str
) -> None:
    """Windows would let the pressed key itself overtake the keys sent before it."""
    play(f"keys: {{P: {BOTH}}}", "+P -P")
    hands.board.hook.clear()
    received = hands.play(script)
    assert received == ["End", *["F"] * script.count("+")]
    assert all(hands.board.hook.decisions)
    names = get_key_names()
    sent = [(names.vk_to_str(code), down) for code, down, _ in hands.board.hook.sent]
    assert sent == [
        ("End", True),
        ("End", False),
        *[("F", True)] * script.count("+"),
        ("F", False),
    ]
    hands.board.hook.clear()
    assert hands.play("300 +F -F") == ["F"]
    assert not any(hands.board.hook.decisions)


@pytest.mark.parametrize(
    "before",
    [
        "+P -P +LShift",  # still held
        "+P -P +D -D",
        "+P -P +D 299 -D",
        "+P -P +G -G",  # does something else
        "+P -P 200",  # the time was over just before
        "+P -P +D -D 299 +D -D",
    ],
)
@pytest.mark.parametrize(("pause", "is_resent"), [(299, True), (300, False)])
def test_the_keys_soon_after_do_not_overtake_what_was_sent(
    play: Callable, hands: Hands, before: str, pause: int, is_resent: bool
) -> None:
    """Windows can have them already. After a pause it cannot."""
    play(f"keys: {{P: {BOTH}, G: H}}", f"{before} {pause}")
    hands.board.hook.clear()
    received = hands.play("+F -F")
    assert received == ["Shift-F" if "LShift" in before else "F"]
    assert hands.board.hook.decisions == [is_resent] * 2
    if "LShift" in before:
        hands.play("-LShift")


def test_without_a_tap_the_other_key_is_left_alone(
    play: Callable, hands: Hands
) -> None:
    """Nothing was sent that it could overtake."""
    assert play("keys: {P: {double_tap: Home}}", "+P -P +F -F") == ["F"]
    assert hands.board.hook.sent == []


@pytest.mark.parametrize(
    ("keys", "script", "received"),
    [
        ("F: G", "+F -F", ["End", "G"]),
        ("F: block", "+F -F", ["End"]),
        ("Shift-F: G", "+LShift +F -F -LShift", ["End", "G"]),
        ("", "+LShift +F -F -LShift", ["End", "Shift-F"]),
        ("", "+LAlt +F -F -LAlt", ["End", "Alt-F"]),
        (HOLDER, "+Muhenkan +H -H -Muhenkan", ["End", "Left"]),
        (HOLDER, "+Muhenkan -Muhenkan", ["End", "F1"]),
        ("O: {tap: Up, double_tap: Down}", "+O -O 1000", ["End", "Up"]),
        ("O: {tap: Up, double_tap: Down}", "+O -O +P -P 1000", ["End", "Up", "End"]),
    ],
)
def test_the_tap_comes_before_what_the_other_key_does(
    play: Callable, keys: str, script: str, received: list[str]
) -> None:
    """Also when that is a modifier, or a key that holds a layer."""
    text = f"keys: {{P: {BOTH}, {keys}}}"
    if HOLDER in keys:
        text += "\nlayers: {A: {keys: {H: Left}}}"
    assert play(text, f"+P -P {script}") == received


def test_the_tap_can_give_the_other_key_its_assignment(play: Callable) -> None:
    """It is done before that is looked up."""
    text = "keys: {P: {tap: {then: {C: F5}}, double_tap: Home}}"
    assert play(text, "+P -P +C -C") == ["F5"]


def test_a_tap_that_fails_does_not_take_the_other_key(
    play: Callable, hands: Hands, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The failure is only logged."""
    play("keys: {P: {tap: minimize_window, double_tap: Home}}", "+P -P")

    def fail() -> None:
        """Stand for a window system that fails."""
        raise OSError

    monkeypatch.setattr(hands.board.keymap, "get_active_window", fail)
    assert hands.play("+F -F") == ["F"]


@pytest.mark.parametrize("everywhere", ["", "P: F9, "])
def test_the_same_key_with_another_assignment_is_another_key(
    play: Callable, everywhere: str
) -> None:
    """As after the release of the layer key."""
    text = LAYER.replace("keys: {", f"keys: {{{everywhere}", 1)
    received = play(text, "+Muhenkan +P -P -Muhenkan +P -P 1000")
    assert received == ["End", "F9" if everywhere else "P"]


def test_the_same_key_in_another_window_is_another_key(
    play: Callable, hands: Hands
) -> None:
    """The assignment of ``apps`` is another one."""
    text, _holder = PLACES["keys of apps"]
    play(text, "")
    _go_to(hands.board, "notepad")
    assert hands.play("+P -P") == []
    _go_to(hands.board, "excel")
    assert hands.play("+P -P 1000") == ["End", "F9"]


@pytest.mark.parametrize("kind", ["button", "wheel"])
def test_the_mouse_does_not_end_the_wait(
    play: Callable, hands: Hands, kind: str
) -> None:
    """Nor does it count as a tap."""
    play(f"keys: {{P: {BOTH}}}", "+P -P 50")
    hands.board.hook.mouse(kind)
    assert hands.play("+P -P 1000") == ["Home"]


def test_the_release_of_the_layer_key_does_not_end_the_wait(play: Callable) -> None:
    """The tap is done when the time is over. The repeats meanwhile do nothing."""
    script = "+Muhenkan +P -Muhenkan 50 +P 50 +P 99"
    assert play(LAYER, f"{script} -P") == []
    assert play(LAYER, f"{script} 1 -P") == ["End"]


@pytest.mark.parametrize(
    ("script", "received"),
    [
        ("+P -P +P +F -F +P +P -P", ["Home", "F", "Home", "Home"]),
        ("+P +F -F +P +P -P", ["End", "F", "End", "End"]),
        ("+P 200 +F -F +P -P", ["End", "F", "End"]),
        # A new press starts anew.
        ("+P +F -F -P +P +P -P", ["End", "F"]),
    ],
)
def test_a_key_held_down_repeats_after_another_key(
    play: Callable, script: str, received: list[str]
) -> None:
    """What was decided holds until the key is released."""
    assert play(f"keys: {{P: {BOTH}}}", script) == received


@pytest.mark.parametrize("everywhere", ["", "P: F9, ", "P: {double_tap: F9}, "])
@pytest.mark.parametrize(
    ("taps", "script", "received"),
    [
        (BOTH, "+P -P +P -Muhenkan +P +P -P", ["Home"] * 3),
        (BOTH, "+P 200 -Muhenkan +P +P -P", ["End"] * 3),
        ("{double_tap: {ime: toggle}}", "+P -P +P -Muhenkan +P +P -P", []),
        ("{double_tap: {then: {C: D}}}", "+P -P +P -Muhenkan +P +P -P", []),
        ("{double_tap: {then: {C: D}}}", "+P -P +P -Muhenkan +C -C +P -P", ["D"]),
        (
            "{tap: {then: {C: D}}, double_tap: A}",
            "+P 200 -Muhenkan +P +C -C +P -P",
            ["D"],
        ),
        ("{double_tap: Home}", "+P -Muhenkan 200 +P +P -P", []),
    ],
)
def test_a_key_held_down_repeats_after_the_layer(
    play: Callable, everywhere: str, taps: str, script: str, received: list[str]
) -> None:
    """The application does not get the key itself, nor what it does elsewhere."""
    text = LAYER.replace(BOTH, taps).replace("keys: {", f"keys: {{{everywhere}", 1)
    assert play(text, f"+Muhenkan {script} -Muhenkan") == received


# -- the modifiers and the IME ------------------------------------------------


@pytest.mark.parametrize(
    ("script", "received"),
    [
        ("+LShift +P -P -LShift 200", ["Shift-End"]),
        ("+LShift +P -P 200 -LShift", ["Shift-End"]),
        ("+LShift +P -P -LShift +F5 -F5", ["Shift-End", "F5"]),
        ("+LShift +P -P +P -P -LShift", ["Shift-Home"]),
        ("+LShift +P -P -LShift +P -P", ["Home"]),
        # Shift is another key.
        ("+P -P +LShift +P -P -LShift 200", ["End", "Shift-End"]),
    ],
)
def test_the_modifiers_are_those_of_the_press(
    play: Callable, hands: Hands, script: str, received: list[str]
) -> None:
    """That of the first tap for ``tap``, and of the second for ``double_tap``."""
    assert play(LAYER, f"+Muhenkan {script} -Muhenkan") == received
    assert hands.board.held == set()


@pytest.fixture
def toggled(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """List the IMEs that are toggled.

    Returns:
        The list, which grows.
    """
    asked: list[object] = []
    toggler = SimpleNamespace(request=asked.append)
    monkeypatch.setattr(toggle_ime, "_toggler", toggler)
    return asked


@pytest.mark.parametrize(
    ("taps", "before", "after", "expected"),
    [
        ("tap: {ime: toggle}, double_tap: Home", "+P -P", "1000", "first"),
        ("tap: {ime: toggle}, double_tap: Home", "+P -P", "+F -F 1000", "first"),
        (
            "tap: {ime: toggle}, double_tap: Home",
            "+P 100 +P",
            "50 +P 50 +P 100 +P -P 1000",
            "first",
        ),
        ("double_tap: {ime: toggle}", "+P -P", "+P 500 +P +P -P 1000", "second"),
    ],
)
def test_the_ime_is_that_of_the_window_at_the_press(
    play: Callable,
    hands: Hands,
    toggled: list[object],
    taps: str,
    before: str,
    after: str,
    expected: str,
) -> None:
    """Another window comes to the front in between. It is toggled only once."""
    play(f"keys: {{P: {{{taps}}}}}", "")
    imes = {"first": FakeImeProvider(), "second": FakeImeProvider()}
    hands.board.keymap.ime_provider = imes["first"]
    hands.play(before)
    hands.board.keymap.ime_provider = imes["second"]
    hands.play(after)
    assert toggled == [imes[expected]]


# -- no tap after all ---------------------------------------------------------


def _reload(board: Keyboard) -> None:
    """Load the same file again."""
    assert board.keymap.configure()


def _fail_to_reload(board: Keyboard) -> None:
    """Load a file with a mistake."""
    assert not board.reload("keys: {P: Hoome}")


def _unhook(board: Keyboard) -> None:
    """Take the keyboard hook out."""
    board.hook.uninstall()


def _hook_again(board: Keyboard) -> None:
    """Put the hook back that Windows took out, as the check of its health does."""
    keymap = board.keymap
    board.hook.uninstall()
    board.hook.install(
        keymap._on_key_event, keymap._on_hook_restored, keymap._on_mouse_event
    )
    board.hook.restore()


def _stand_aside(board: Keyboard, *, notice: bool) -> None:
    """Start the dev keyrein.

    Args:
        board: The keyboard of the everyday one.
        notice: Whether that looks for it before the time is over.
    """
    aside = StandAside(board.keymap, board.hook, lambda: True)  # ty: ignore[invalid-argument-type]
    board.keymap._stands_aside = aside.check
    if notice:
        aside.check()


@pytest.mark.parametrize("held", ["", "-P"])
@pytest.mark.parametrize(
    "interrupt",
    [
        _reload,
        _fail_to_reload,
        _unhook,
        _hook_again,
        lambda board: _stand_aside(board, notice=True),
        lambda board: _stand_aside(board, notice=False),
    ],
)
def test_an_interrupted_wait_does_no_tap(
    play: Callable,
    hands: Hands,
    monkeypatch: pytest.MonkeyPatch,
    interrupt: Callable[[Keyboard], None],
    held: str,
) -> None:
    """Not even when the timer was already on its way."""
    play(f"keys: {{P: {BOTH}}}", f"+P {held}")
    monkeypatch.setattr(
        hands.board.hook, "release_stuck_modifiers", lambda: None, raising=False
    )
    interrupt(hands.board)
    hands.board.hook.clear()
    assert hands.play("1000") == []
    assert hands.ring_all() == []
    assert hands.board.hook.sent == []


def test_after_a_reload_the_next_press_is_the_first(
    play: Callable, hands: Hands
) -> None:
    """The one before it is forgotten."""
    play(f"keys: {{P: {BOTH}}}", "+P -P")
    _reload(hands.board)
    assert hands.play("+P -P 1000") == ["End"]


# -- together with other features ---------------------------------------------


def test_the_list_of_key_bindings_does_the_double_tap(
    play: Callable, hands: Hands
) -> None:
    """It is one row, and works at once."""
    play(f"keys: {{P: {BOTH}}}", "")
    source = KeyBindingsSource()
    (row,) = source.candidates()
    assert row.display == "DoubleTap(tap='End', double_tap='Home')"
    source.on_chosen(row, 0)
    assert hands.board.hook.received == ["Home"]
    assert hands.play("1000") == []


@pytest.mark.parametrize(
    ("taps", "start", "stop"),
    [
        ("tap: End, double_tap: record_macro", "+P -P +P -P", "+P -P +P -P"),
        ("tap: record_macro, double_tap: End", "+P -P 200", "+P -P 200"),
        ("tap: record_macro, double_tap: End", "+P -P 200", "+P 200 -P"),
        ("tap: record_macro, double_tap: End", "+P -P 200", "+P -P +F -F"),
    ],
)
def test_the_taps_that_stop_a_recording_are_not_in_it(
    play: Callable, hands: Hands, taps: str, start: str, stop: str
) -> None:
    """Played back, they would do what one tap does, or record anew."""
    play(f"keys: {{P: {{{taps}}}}}", f"{start} +A -A {stop}")
    buffer = hands.board.keymap.replay_buffer
    names = get_key_names()
    assert not buffer.recording
    assert [(names.vk_to_str(code), down) for code, down in buffer.seq] == [
        ("A", True),
        ("A", False),
    ]


def test_a_full_recording_loses_no_earlier_taps(play: Callable, hands: Hands) -> None:
    """The tap that stops it was not recorded, so there is nothing to take out."""
    play("keys: {P: {tap: record_macro, double_tap: End}}", "")
    buffer = hands.board.keymap.replay_buffer
    buffer.max_seq = 4
    assert hands.play("+P -P 200 +P -P +P -P 200") == ["End"]
    recorded = list(buffer.seq)
    assert len(recorded) == 4
    hands.play("+P -P 200")
    assert not buffer.recording
    assert buffer.seq == recorded


@pytest.mark.parametrize("taps", [0, 2])
def test_a_new_recording_loses_nothing_to_a_tap_in_the_old_one(
    play: Callable, hands: Hands, taps: int
) -> None:
    """The repeats of another key can end one recording and start the next meanwhile."""
    text = "keys: {R: record_macro, P: {tap: record_macro, double_tap: End}}"
    play(text, "+R -R +A -A +P -P")
    buffer = hands.board.keymap.replay_buffer
    buffer.stop_recording()
    buffer.start_recording()
    code = get_key_names().str_to_vk("B")
    for _ in range(taps):
        buffer.record(code, True)
        buffer.record(code, False)
    hands.play("200")
    assert not buffer.recording
    assert buffer.seq == [(code, True), (code, False)] * taps


def test_a_double_tap_can_be_recorded(play: Callable, hands: Hands) -> None:
    """A macro keeps no times, so two slow taps count as fast ones."""
    play(f"keys: {{P: {BOTH}}}", "")
    buffer = hands.board.keymap.replay_buffer
    buffer.start_recording()
    assert hands.play("+P -P 1000 +P -P 1000") == ["End", "End"]
    buffer.stop_recording()
    hands.board.hook.received.clear()
    for code, down in buffer.seq:
        hands.board.hook.key(code, down, "replay")
    assert hands.board.hook.received == ["Home"]
