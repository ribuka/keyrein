"""What the keys do with a key assignment file: layers, taps, text, the IME."""

import datetime
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from desktop_io.platform.win import hook
from desktop_io.vk import get_key_names
from keyhac.core.clipboard_history import ClipboardHistory
from keyhac.core.keymap import Keymap
from keyhac.platform.fake import FakeFocusProvider, FakeInputHook
from keyrein import engine_actions, locations
from keyrein.first_load import load_first_configuration
from tests.keyrein.conftest import Clock, Keyboard

Start = Callable[[str], Keyboard]

ONE_LAYER = """
keys:
  Muhenkan: {tap: {ime: off}, hold: {layer: Move}}
layers:
  Move:
    keys:
      H: Left
      Shift-V: Ctrl-V
      C: Ctrl-C
      A: {text: abc}
      T: {date: "%Y-%m-%d"}
      I: {ime: on}
      L: [Home, Shift-End, {text: "↓"}, {date: "%H"}]
      W: block
"""
BLOCKING = ONE_LAYER.replace("    keys:\n      H", "    unlisted: block\n    keys:\n      H")
TWO_HOLDERS = """
keys:
  Muhenkan: {tap: {ime: off}, hold: {layer: Move}}
  Henkan: {tap: {ime: on}, hold: {layer: Move}}
layers:
  Move:
    unlisted: block
    keys:
      H: Left
      Henkan: F1
"""
TWO_LAYERS = """
keys:
  Muhenkan: {tap: {ime: off}, hold: {layer: One}}
  Henkan: {tap: {ime: on}, hold: {layer: Two}}
layers:
  One: {unlisted: block, keys: {H: Left}}
  Two: {unlisted: block, keys: {H: Right}}
"""


# -- keys outside the layers --------------------------------------------------


def test_a_key_not_assigned_stays_as_it_is(keyboard: Start) -> None:
    """The acceptance test "A alone is an a"."""
    assert keyboard(ONE_LAYER).tap("A") == ["A"]


@pytest.mark.parametrize(
    ("action", "received"),
    [
        ("Ctrl-C", ["Ctrl-C"]),
        ("lctrl-return", ["Ctrl-Return"]),
        ("{text: Ctrl-C}", ["'Ctrl-C'"]),
        ("{text: '😀 مرحبا'}", ["'😀 مرحبا'"]),
        ("{ime: on}", ["Kana"]),
        ("{ime: off}", ["Eisu"]),
        ("[Ctrl-A, {text: x}, {ime: off}, 1]", ["Ctrl-A", "'x'", "Eisu", "1"]),
        ("[B]", ["B"]),
        ("block", []),
        ("1", ["1"]),
        ("(65)", ["A"]),
    ],
)
def test_a_key_does_what_is_written(
    keyboard: Start, action: str, received: list[str]
) -> None:
    """Each kind of action, as the only one of the file."""
    assert keyboard(f"keys: {{F1: {action}}}").tap("F1") == received


def test_a_key_written_as_a_number_or_a_switch_is_a_key(keyboard: Start) -> None:
    """YAML would make a number of ``1``, and a boolean of ``n`` or ``Y``."""
    board = keyboard("keys: {1: 2, n: y, Y: N, (255): F1}")
    assert [board.tap(key) for key in ("1", "N", "Y", "(255)")] == [
        ["2"],
        ["Y"],
        ["N"],
        ["F1"],
    ]


def test_modifiers_must_match_outside_the_layers(keyboard: Start) -> None:
    """``Ctrl-B`` says nothing about Ctrl + Shift + B, nor B about Shift + B."""
    board = keyboard("keys: {Ctrl-B: Left, B: Right, RShift-C: Up}")
    assert board.tap("LCtrl", "B") == ["Left"]
    assert board.tap("RCtrl", "B") == ["Left"]
    assert board.tap("LCtrl", "LShift", "B") == ["Ctrl-Shift-B"]
    assert board.tap("LShift", "B") == ["Shift-B"]
    assert board.tap("RShift", "C") == ["Up"]
    assert board.tap("LShift", "C") == ["Shift-C"]


@pytest.mark.parametrize("text", ["", "# nothing yet\n", "\ufeff", "{}"])
def test_a_file_without_assignments_changes_no_key(keyboard: Start, text: str) -> None:
    """An empty file is not a mistake."""
    board = keyboard(text)
    assert board.tap("Muhenkan") == ["Muhenkan"]
    assert board.tap("LShift", "H") == ["Shift-H"]


# -- a key that holds a layer -------------------------------------------------


def test_a_layer_works_only_while_its_key_is_held(keyboard: Start) -> None:
    """At once, without waiting for a long press."""
    board = keyboard(ONE_LAYER)
    assert board.down("Muhenkan") == []
    assert board.tap("H") == ["Left"]
    assert board.tap("H") == ["Left"]
    assert board.up("Muhenkan") == []
    assert board.tap("H") == ["H"]


def test_a_repeating_key_keeps_the_layer(keyboard: Start) -> None:
    """Windows repeats the key that was pressed last, also a layer key."""
    board = keyboard(ONE_LAYER)
    assert board.down("Muhenkan", "Muhenkan", "Muhenkan", "H", "H") == ["Left", "Left"]
    assert board.up("H", "Muhenkan") == []


def test_a_layer_key_tapped_alone_does_its_tap(keyboard: Start) -> None:
    """The tap comes on release, and not after another key was pressed."""
    board = keyboard(TWO_HOLDERS)
    assert board.down("Muhenkan") == []
    assert board.up("Muhenkan") == ["Eisu"]
    assert board.tap("Henkan") == ["Kana"]
    assert board.tap("Muhenkan", "H") == ["Left"]


@pytest.mark.parametrize("kind", ["button", "wheel"])
def test_a_mouse_action_in_between_cancels_the_tap(keyboard: Start, kind: str) -> None:
    """The layer key was a modifier for the mouse then."""
    board = keyboard(ONE_LAYER)
    board.down("Muhenkan")
    board.hook.mouse(kind)
    assert board.up("Muhenkan") == []


def test_a_layer_key_without_a_tap_does_nothing_alone(keyboard: Start) -> None:
    """``tap`` can be left out."""
    board = keyboard("""
keys: {Muhenkan: {hold: {layer: A}}}
layers: {A: {keys: {H: Left}}}
""")
    assert board.tap("Muhenkan") == []


def test_a_layer_key_released_first_ends_the_layer(keyboard: Start) -> None:
    """The key pressed in the layer is not left held down."""
    board = keyboard(ONE_LAYER)
    assert board.down("Muhenkan", "H") == ["Left"]
    assert board.up("Muhenkan", "H") == []
    assert board.tap("H") == ["H"]


# -- actions in a layer -------------------------------------------------------


def test_a_layer_types_text(keyboard: Start) -> None:
    """The acceptance test of R03; the tap of the layer key does not follow."""
    assert keyboard(ONE_LAYER).tap("Muhenkan", "A") == ["'abc'"]


def test_a_date_is_that_of_the_key_press(
    keyboard: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also when midnight passed since keyrein started."""
    board = keyboard(ONE_LAYER)
    now = datetime.datetime(2026, 12, 31, 23, 59, 59)
    monkeypatch.setattr(engine_actions, "_now", lambda: now)
    assert board.tap("Muhenkan", "T") == ["'2026-12-31'"]
    now += datetime.timedelta(seconds=1)
    assert board.tap("Muhenkan", "T") == ["'2027-01-01'"]


def test_a_list_is_sent_in_order(
    keyboard: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keys and text stay in the order they are written."""
    now = datetime.datetime(2026, 12, 31, 9)
    monkeypatch.setattr(engine_actions, "_now", lambda: now)
    received = keyboard(ONE_LAYER).tap("Muhenkan", "L")
    assert received == ["Home", "Shift-End", "'↓'", "'09'"]


# -- modifiers in a layer -----------------------------------------------------


@pytest.mark.parametrize(
    ("held", "received"),
    [
        (["LShift"], "Shift-Left"),
        (["RShift"], "Shift-Left"),
        (["LCtrl", "LShift"], "Ctrl-Shift-Left"),
        (["LAlt"], "Alt-Left"),
        (["LWin"], "Win-Left"),
    ],
)
def test_held_modifiers_pass_on_to_the_key_sent(
    keyboard: Start, held: list[str], received: str
) -> None:
    """Whether they are pressed before the layer key or after it."""
    board = keyboard(ONE_LAYER)
    assert board.tap("Muhenkan", *held, "H") == [received]
    assert board.tap(*held, "Muhenkan", "H") == [received]


@pytest.mark.parametrize("side", ["LShift", "RShift"])
def test_a_modifier_passes_on_as_the_side_that_is_held(
    keyboard: Start, side: str
) -> None:
    """The other side is not pressed, and this one is not released."""
    board = keyboard(ONE_LAYER)
    board.down("Muhenkan", side)
    board.hook.sent.clear()
    board.tap("H")
    assert {get_key_names().vk_to_str(code) for code, *_ in board.hook.sent} == {"Left"}
    board.up(side, "Muhenkan")


def test_a_modifier_the_key_sent_has_already_is_not_doubled(keyboard: Start) -> None:
    """Ctrl held with an assignment to Ctrl-C is still Ctrl-C."""
    board = keyboard(ONE_LAYER)
    assert board.tap("Muhenkan", "LCtrl", "C") == ["Ctrl-C"]
    assert board.tap("Muhenkan", "RCtrl", "C") == ["Ctrl-C"]
    assert board.tap("Muhenkan", "LShift", "C") == ["Ctrl-Shift-C"]


def test_an_assignment_with_the_modifier_comes_first(keyboard: Start) -> None:
    """What is written for Shift + V sends no Shift."""
    board = keyboard(BLOCKING)
    assert board.tap("Muhenkan", "LShift", "V") == ["Ctrl-V"]
    assert board.tap("Muhenkan", "V") == []


@pytest.mark.parametrize(
    ("key", "received"), [("A", ["'abc'"]), ("I", ["Kana"]), ("W", [])]
)
def test_other_actions_take_no_modifiers(
    keyboard: Start, key: str, received: list[str]
) -> None:
    """Text, the IME and block do the same with Shift as without."""
    board = keyboard(ONE_LAYER)
    assert board.tap("Muhenkan", key) == received
    assert board.tap("Muhenkan", "LShift", key) == received


# -- keys not written in a layer ----------------------------------------------


def test_unlisted_block_stops_the_other_keys(keyboard: Start) -> None:
    """With modifiers too, but only while the layer key is held."""
    board = keyboard(BLOCKING)
    assert board.tap("Muhenkan", "Z") == []
    assert board.tap("Muhenkan", "Num1") == []
    assert board.tap("Muhenkan", "LCtrl", "Z") == []
    assert board.tap("Muhenkan", "H") == ["Left"]
    assert board.tap("Z") == ["Z"]


def test_unlisted_block_leaves_the_modifiers_alone(keyboard: Start) -> None:
    """The application sees Shift go down and up."""
    board = keyboard(BLOCKING)
    board.down("Muhenkan", "LShift")
    assert board.held == {"LShift"}
    board.up("LShift", "Muhenkan")


@pytest.mark.parametrize("layer_key_up_first", [True, False])
@pytest.mark.parametrize("key", ["W", "Z"])
def test_a_blocked_key_is_not_seen_released_either(
    keyboard: Start, key: str, layer_key_up_first: bool
) -> None:
    """Some shortcuts act on the release. W is written as block, Z is not listed."""
    board = keyboard(BLOCKING)
    board.down("Muhenkan", key, key)
    board.up(*(("Muhenkan", key) if layer_key_up_first else (key, "Muhenkan")))
    assert key not in board.released
    assert board.tap(key) == [key]
    assert board.released[-1] == key


def test_a_key_blocked_outside_the_layers_is_not_seen_released(
    keyboard: Start,
) -> None:
    """The same for ``block`` in the top-level keys."""
    board = keyboard("keys: {F13: block}")
    assert board.tap("F13") == []
    assert board.released == []


def test_a_reload_does_not_forget_a_blocked_key(keyboard: Start) -> None:
    """It can be chosen in the tray menu while the key is held."""
    board = keyboard("keys: {F13: block}")
    board.down("F13")
    assert board.reload("")
    board.up("F13")
    assert "F13" not in board.released
    assert board.tap("F13") == ["F13"]
    assert board.released[-1] == "F13"


class _Switch:
    """The console's check box for the keyboard hook."""

    def __init__(self, board: Keyboard) -> None:
        """Start with the hook on."""
        self._board = board

    def off(self) -> None:
        """Take the hook out: the application gets every key from now on."""
        self._board.hook.uninstall()

    def on(self) -> None:
        """Load the configuration, and put the hook back."""
        keymap = self._board.keymap
        assert keymap.configure()
        self._board.hook.install(
            keymap._on_key_event, keymap._on_hook_restored, keymap._on_mouse_event
        )


@pytest.mark.parametrize("layer", ["keys: {W: block}", "unlisted: block, keys: {H: A}"])
@pytest.mark.parametrize("everywhere", ["", ", W: F1"])
def test_a_blocked_key_stays_blocked_until_it_is_released(
    keyboard: Start, layer: str, everywhere: str
) -> None:
    """Its repeats do nothing after the layer key is up. A new press does."""
    board = keyboard(
        f"keys: {{Muhenkan: {{hold: {{layer: A}}}}{everywhere}}}\n"
        f"layers: {{A: {{{layer}}}}}"
    )
    assert board.down("Muhenkan", "W", "W") == []
    board.up("Muhenkan")
    assert board.down("W", "W") == []
    board.up("W")
    assert "W" not in board.released
    assert board.tap("W") == (["F1"] if everywhere else ["W"])


def test_a_blocked_key_works_again_when_its_release_was_missed(
    keyboard: Start, clock: Clock
) -> None:
    """The next press is a new one, and so are the repeats of that."""
    board = keyboard(BLOCKING)
    board.down("Muhenkan", "Space")
    board.up("Muhenkan")
    clock.now += 2.1
    assert board.down("Space", "Space") == ["Space", "Space"]
    board.up("Space")
    assert board.released[-1] == "Space"


def test_the_repeats_of_a_blocked_key_are_not_recorded(keyboard: Start) -> None:
    """They do nothing, and would leave less room for the rest of the macro."""
    board = keyboard(BLOCKING)
    buffer = board.keymap.replay_buffer
    buffer.start_recording()
    board.down("Muhenkan", "Space", "Space", "Space")
    board.up("Space", "Muhenkan")
    board.tap("A")
    names = get_key_names()
    assert [(names.vk_to_str(code), down) for code, down in buffer.seq] == [
        ("Muhenkan", True),
        ("Space", True),
        ("Space", False),
        ("Muhenkan", False),
        ("A", True),
        ("A", False),
    ]


def test_a_key_seen_before_the_hook_was_off_can_be_blocked(keyboard: Start) -> None:
    """Its release was missed, and the next press is blocked as a whole."""
    board = keyboard(BLOCKING)
    switch = _Switch(board)
    assert board.down("Space") == ["Space"]
    switch.off()
    board.up("Space")
    switch.on()
    board.released.clear()
    assert board.tap("Muhenkan", "Space") == []
    assert "Space" not in board.released


def test_a_key_blocked_before_the_hook_was_off_is_seen_released(
    keyboard: Start,
) -> None:
    """The application got a press of it while the hook was off."""
    board = keyboard(BLOCKING)
    switch = _Switch(board)
    board.down("Muhenkan", "Space")
    switch.off()
    board.up("Space", "Muhenkan")
    assert board.down("Space") == ["Space"]
    switch.on()
    board.up("Space")
    assert board.held == set()


def test_a_key_whose_repeats_are_blocked_is_seen_released(keyboard: Start) -> None:
    """Ctrl + Space is not assigned; Space alone is, and is what repeats later."""
    board = keyboard("keys: {Space: block}")
    assert board.down("LCtrl", "Space") == ["Ctrl-Space"]
    board.up("LCtrl")
    assert board.down("Space", "Space") == []
    board.up("Space")
    assert board.held == set()


@pytest.mark.parametrize(
    ("state", "pressed"), [(0, False), (1, False), (-0x8000, True), (-0x7FFF, True)]
)
def test_windows_is_asked_whether_a_key_is_down_now(
    monkeypatch: pytest.MonkeyPatch, state: int, pressed: bool
) -> None:
    """The lowest bit only says that it was pressed at some time before."""
    monkeypatch.setattr(hook.user32, "GetAsyncKeyState", lambda _code: state)
    assert hook.WinInputHook().is_pressed(0x20) is pressed


def test_a_key_held_since_before_the_layer_is_seen_released(keyboard: Start) -> None:
    """The application saw it pressed, whatever the layer does with its repeats."""
    board = keyboard(BLOCKING)
    assert board.down("Z") == ["Z"]
    assert board.down("Muhenkan", "Z") == []
    board.up("Z", "Muhenkan")
    assert board.held == set()


@pytest.mark.parametrize("unlisted", ["", "    unlisted: pass\n"])
def test_unlisted_keys_pass_by_default(keyboard: Start, unlisted: str) -> None:
    """The application gets them without a trace of the layer."""
    board = keyboard(ONE_LAYER.replace("  Move:\n", f"  Move:\n{unlisted}"))
    assert board.tap("Muhenkan", "Z") == ["Z"]
    assert board.tap("Muhenkan", "LShift", "Z") == ["Shift-Z"]


# -- several keys and layers --------------------------------------------------


def test_either_of_two_keys_holds_the_layer(keyboard: Start) -> None:
    """And both together do."""
    board = keyboard(TWO_HOLDERS)
    assert board.tap("Muhenkan", "H") == ["Left"]
    assert board.tap("Henkan", "H") == ["Left"]
    assert board.down("Muhenkan", "Henkan", "H")[-1] == "Left"
    board.up("H", "Henkan", "Muhenkan")


def test_a_layer_key_can_be_assigned_for_the_other_one(keyboard: Start) -> None:
    """It works while the other is held, not while it repeats itself."""
    board = keyboard(TWO_HOLDERS)
    assert board.down("Muhenkan") == []
    assert board.down("Henkan") == ["F1"]
    board.up("Henkan", "Muhenkan")
    assert board.down("Henkan", "Henkan") == []
    board.up("Henkan")


def test_two_layers_held_together_do_nothing(keyboard: Start) -> None:
    """Keys pass, whatever either layer says about them."""
    board = keyboard(TWO_LAYERS)
    assert board.tap("Muhenkan", "H") == ["Left"]
    assert board.tap("Henkan", "H") == ["Right"]
    board.down("Muhenkan", "Henkan")
    assert board.tap("H") == ["H"]
    assert board.tap("Z") == ["Z"]
    board.up("Henkan")
    assert board.tap("H") == ["Left"]
    board.up("Muhenkan")


def test_four_layers_work(keyboard: Start) -> None:
    """The most there can be."""
    holders = {"Muhenkan": "F1", "Henkan": "F2", "CapsLock": "F3", "Apps": "F4"}
    keys = [f"  {key}: {{hold: {{layer: To{to}}}}}" for key, to in holders.items()]
    layers = [f"  To{to}: {{keys: {{H: {to}}}}}" for to in holders.values()]
    board = keyboard("\n".join(["keys:", *keys, "layers:", *layers]))
    assert [board.tap(key, "H") for key in holders] == [[to] for to in holders.values()]


# -- loading again ------------------------------------------------------------


def test_a_reload_while_a_layer_is_held_ends_it(keyboard: Start) -> None:
    """Nothing stays held, in keyrein or in the application."""
    board = keyboard(ONE_LAYER)
    board.down("LShift", "Muhenkan")
    assert board.reload("keys: {F1: F2}")
    board.up("Muhenkan", "LShift")
    assert board.held == set()
    assert board.tap("H") == ["H"]


def test_a_failed_reload_keeps_what_worked(keyboard: Start) -> None:
    """The assignments, the layer, its unlisted keys, and the tap."""
    board = keyboard(BLOCKING)
    assert not board.reload("keys: {H: Lefft}")
    assert board.tap("Muhenkan", "H") == ["Left"]
    assert board.tap("Muhenkan", "LShift", "H") == ["Shift-Left"]
    assert board.tap("Muhenkan", "Z") == []
    assert board.tap("Muhenkan") == ["Eisu"]


def test_a_first_load_that_fails_leaves_the_keys_alone(tmp_path: Path) -> None:
    """Keyrein runs without assignments until the file is corrected."""
    path = tmp_path / "keymap.yml"
    path.write_text("keys: {H: Lefft}", encoding="utf-8")
    board = Keyboard(path)
    assert not board.loaded
    assert board.tap("LShift", "H") == ["Shift-H"]
    assert board.reload("keys: {H: Left}")
    assert board.tap("H") == ["Left"]


# -- files --------------------------------------------------------------------


def test_the_default_configuration_moves_with_the_left_windows_key(
    tmp_path: Path,
) -> None:
    """``config/keymap.yml`` loads, and Win + J/K/I/L are the arrows."""
    path = tmp_path / "keymap.yml"
    path.write_bytes(locations.shared_config().read_bytes())
    board = Keyboard(path)
    assert board.loaded
    assert [board.tap("LWin", key) for key in "JKIL"] == [
        ["Left"],
        ["Down"],
        ["Up"],
        ["Right"],
    ]


def test_a_missing_file_is_a_copy_of_the_default(tmp_path: Path) -> None:
    """As with ``--config`` and a new name, in a folder that is not there yet."""
    path = tmp_path / "新しい" / "my keys.yml"
    default = locations.shared_config()
    board = Keyboard(path, template=default)
    assert board.loaded
    assert path.read_bytes() == default.read_bytes()
    assert board.tap("LWin", "J") == ["Left"]


def test_the_default_can_be_restored_after_it_was_deleted(tmp_path: Path) -> None:
    """Edit Config writes it again while keyrein runs it, even with a mistake in it."""
    for text in ("keys: {F1: F2}", "keys: {F1: Lefft}"):
        path = tmp_path / str(len(text)) / "keymap.yml"
        path.parent.mkdir()
        path.write_text(text, encoding="utf-8")
        board = Keyboard(path, template=path)
        path.unlink()
        board.keymap.edit_config()
        assert path.read_text(encoding="utf-8") == text


def test_a_deleted_file_is_a_copy_of_the_default_as_it_is_now(tmp_path: Path) -> None:
    """Not as it was when keyrein started."""
    default = tmp_path / "keymap.yml"
    default.write_text("keys: {F1: F2}", encoding="utf-8")
    board = Keyboard(tmp_path / "mine.yml", template=default)
    default.write_text("keys: {F1: F3}", encoding="utf-8")
    board.path.unlink()
    board.keymap.edit_config()
    assert board.path.read_text(encoding="utf-8") == "keys: {F1: F3}"


# -- clipboard_history --------------------------------------------------------


@pytest.fixture
def history(keyboard: Start, tmp_path: Path) -> tuple[Keyboard, ClipboardHistory]:
    """Give a running keyrein a clipboard history with a file of its own.

    Returns:
        Both.
    """
    board = keyboard("")
    clipboard = ClipboardHistory(None, str(tmp_path / "clipboard.json"))
    board.keymap._clipboard_history = clipboard
    return board, clipboard


def test_clipboard_settings_are_used_and_go_back(
    history: tuple[Keyboard, ClipboardHistory],
) -> None:
    """A setting taken out of the file is Keyhac's default after a reload."""
    board, clipboard = history

    def settings() -> tuple[bool, int, int]:
        return clipboard.persist, clipboard.max_items, clipboard.max_data_size

    assert board.reload(
        "clipboard_history: {persist: false, max_items: 1, max_data_size: 20}"
    )
    assert settings() == (False, 1, 20)
    clipboard.dirty = True
    clipboard.flush()
    assert not Path(clipboard.filename).exists()
    assert board.reload("clipboard_history: {persist: true}")
    clipboard.flush()
    assert Path(clipboard.filename).exists()
    assert settings() == (True, 1000, 10 * 1024 * 1024)
    assert board.reload("clipboard_history: {max_items: 5}")
    assert settings() == (True, 5, 10 * 1024 * 1024)
    assert board.reload("")
    assert settings() == (True, 1000, 10 * 1024 * 1024)


class _Clipboard:
    """A clipboard that holds a text, or nothing."""

    def __init__(self, text: str | None) -> None:
        """Put the text there."""
        self._text = text

    def get_text(self) -> str | None:
        """Give the text."""
        return self._text

    def set_text(self, text: str) -> None:
        """Take no other."""


def _started_with(
    tmp_path: Path, config: str, saved: int, copied: str | None = "now"
) -> ClipboardHistory:
    """Start keyrein with a saved history, and let it save once.

    Args:
        tmp_path: The folder of the test.
        config: The key assignment file.
        saved: How many texts were saved before.
        copied: What is on the clipboard.

    Returns:
        The history.
    """
    file = tmp_path / "clipboard.json"
    items = [{"type": "string", "data": str(number)} for number in range(saved)]
    file.write_text(json.dumps({"clipboard_history": items}), encoding="utf-8")
    path = tmp_path / "keymap.yml"
    path.write_text(config, encoding="utf-8")
    keymap = Keymap(
        FakeInputHook("jis"), FakeFocusProvider(), "windows", config_path=str(path)
    )
    history = ClipboardHistory(_Clipboard(copied), str(file))
    keymap._clipboard_history = history
    load_first_configuration(keymap, history)
    history.flush()
    return history


def _saved(history: ClipboardHistory) -> list[str]:
    """Read back the texts on the disk, latest first."""
    data = json.loads(Path(history.filename).read_text(encoding="utf-8"))
    return [item["data"] for item in data["clipboard_history"]]


@pytest.mark.parametrize(
    ("config", "kept"),
    [
        ("clipboard_history: {max_items: 1500}", 1500),
        ("clipboard_history: {max_items: 3}", 3),
        ("", 1000),
    ],
)
def test_a_start_keeps_as_much_history_as_the_file_says(
    tmp_path: Path, config: str, kept: int
) -> None:
    """The limit is known before anything is cut: what is cut is gone for good."""
    saved = _saved(_started_with(tmp_path, config, 1500))
    assert saved == ["now", *(str(number) for number in range(kept - 1))]


def test_a_lower_limit_is_used_without_a_new_copy(tmp_path: Path) -> None:
    """Also with nothing on the clipboard."""
    history = _started_with(tmp_path, "clipboard_history: {max_items: 3}", 5, None)
    assert _saved(history) == ["0", "1", "2"]


def test_a_start_with_a_wrong_file_does_not_touch_the_saved_history(
    tmp_path: Path,
) -> None:
    """Neither its length nor ``persist`` is known, until the file is corrected."""
    history = _started_with(tmp_path, "keys: {H: Lefft}", 1500)
    assert len(_saved(history)) == 1500
    assert "now" not in _saved(history)
    assert len(list(history.items())) == 1500


@pytest.mark.parametrize(("text", "kept"), [("あいう", False), ("あ", True), ("abcd", True)])
def test_the_largest_item_is_counted_in_bytes(
    history: tuple[Keyboard, ClipboardHistory], text: str, kept: bool
) -> None:
    """A Japanese character is three of them in UTF-8."""
    board, clipboard = history
    assert board.reload("clipboard_history: {max_data_size: 4}")
    clipboard.add_item(text)
    assert [item for item, _label in clipboard.items()] == ([text] if kept else [])
