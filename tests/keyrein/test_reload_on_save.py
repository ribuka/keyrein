"""Reload Config on Save: when the saved file is loaded, and what is shown."""

import logging
import os
from collections.abc import Callable
from pathlib import Path

import pytest
from puikit import MenuItem

from keyhac.core.settings import Settings
from keyhac.ui.console import ConsoleWindow
from keyrein import reload_on_save
from keyrein.key_tables import KeyTables
from keyrein.reload_on_save import ReloadOnSave
from keyrein.stand_aside import StandAside
from tests.keyrein.conftest import Clock, Hands, Keyboard

#: What P does shows which content is in effect.
FIRST = "keys: {P: Home}"
SECOND = "keys: {P: End}"
THIRD = "keys: {P: Insert}"
PART = "keys: {P:"
LAYER = "keys: {Muhenkan: {tap: F1, hold: {layer: Move}, hold_immediately: true}, P: Home}\nlayers: {Move: {keys: {H: Left}}}"
#: P sends a list that takes three seconds.
LIST = "keys: {P: [Home, {wait: 3000}, End], Q: Insert}"
ONE_MISTAKE = "keys: {P: Hoome}"
THREE_MISTAKES = "keys:\n  P: Hoome\n  Q: Ennd\n  R: Insrt\n"

RELOADED = ("keyrein", "Config reloaded", 2)


class Desk:
    """A keyboard, and an editor that saves the file while keyrein watches it.

    Attributes:
        board: The keyboard.
        reload: What is tested. It starts switched off.
        loads: How often it had the engine load the file.
        shown: What it showed: the name, the text and the seconds.
        dev_runs: Whether the dev keyrein is running.
        just_before_loading: Called when the engine is about to load the file.
    """

    def __init__(self, board: Keyboard, clock: Clock, settings: Path) -> None:
        """Start keyrein.

        Args:
            board: The keyboard, with the file loaded.
            clock: The clock to move.
            settings: Where the settings of the app are.
        """
        self.board = board
        self.dev_runs = False
        self.shown: list[tuple[str, str, float]] = []
        self.loads = 0
        self.just_before_loading: Callable[[], object] = lambda: None
        self._clock = clock
        self._settings = settings
        self._configure = board.keymap.configure
        self._aside = StandAside(board.keymap, board.hook, lambda: self.dev_runs)  # ty: ignore[invalid-argument-type]
        board.keymap._stands_aside = self._aside.check
        board.keymap.pop_balloon = lambda *balloon: self.shown.append(balloon)
        self.start_again()

    def start_again(self) -> None:
        """Make it anew, as the next start of the app does."""
        self.reload = ReloadOnSave(
            self.board.keymap,
            Settings(str(self._settings)),
            lambda: self._aside.active,
            lambda: self._clock.now,
        )
        self.board.keymap.configure = self._count

    def _count(self) -> bool:
        """Load the file for `reload`, and count it."""
        self.loads += 1
        self.just_before_loading()
        return self._configure()

    def load_by_hand(self) -> bool:
        """Do what Reload Config does.

        Returns:
            Whether the file loaded.
        """
        return self._configure()

    def switch_on(self) -> None:
        """Switch it on, and forget the load that comes with it."""
        self.reload.toggle()
        assert self.reload.is_on
        self.loads = 0
        self.shown.clear()

    def save(self, text: str) -> None:
        """Write over the file.

        Args:
            text: Its new content.
        """
        self.board.path.write_text(text, encoding="utf-8")

    def wait(self, tenths: int) -> None:
        """Let time pass, with the timer of the console going off.

        Args:
            tenths: How long, in tenths of a second.
        """
        start = self._clock.now
        for number in range(1, tenths + 1):
            self._clock.now = round(start + number / 10, 1)
            self._aside.check()
            self.reload.check()

    @property
    def in_effect(self) -> list[str]:
        """What P sends now."""
        return self.board.tap("P")


@pytest.fixture
def desk(keyboard: Callable[[str], Keyboard], clock: Clock, tmp_path: Path) -> Desk:
    """Provide a desk where it is off and `FIRST` is in effect.

    Returns:
        The desk.
    """
    return Desk(keyboard(FIRST), clock, tmp_path / "data" / "settings.json")


# -- saving -------------------------------------------------------------------


def _write_over(desk: Desk) -> None:
    """Save as an editor does that opens the file and writes."""
    desk.save(SECOND)


def _replace(desk: Desk) -> None:
    """Save as an editor does that writes another file and puts it there."""
    other = desk.board.path.with_suffix(".tmp")
    other.write_text(SECOND, encoding="utf-8")
    other.replace(desk.board.path)


def _write_in_two_parts(desk: Desk) -> None:
    """Save a file so slowly that keyrein looks at it in between."""
    desk.save(PART)
    desk.wait(3)
    desk.save(SECOND)


@pytest.mark.parametrize("save", [_write_over, _replace, _write_in_two_parts])
@pytest.mark.parametrize("tenths_since_a_look", range(5))
def test_a_saved_file_is_in_effect_within_a_second(
    desk: Desk, save: Callable[[Desk], None], tenths_since_a_look: int
) -> None:
    """It is loaded once, however it is saved and whenever keyrein looks."""
    desk.switch_on()
    desk.wait(5 + tenths_since_a_look)
    save(desk)
    desk.wait(10)
    assert desk.in_effect == ["End"]
    desk.wait(30)
    assert desk.loads == 1
    assert desk.shown == [RELOADED]


@pytest.mark.usefixtures("symlinks_allowed")
def test_a_change_behind_a_link_is_loaded(
    desk: Desk, clock: Clock, tmp_path: Path
) -> None:
    """In a worktree, the file is a link to that of the main worktree."""
    own = tmp_path / "main worktree.yml"
    own.write_text(FIRST, encoding="utf-8")
    link = tmp_path / "link.yml"
    link.symlink_to(own)
    linked = Desk(Keyboard(link), clock, tmp_path / "linked" / "settings.json")
    linked.switch_on()
    own.write_text(SECOND, encoding="utf-8")
    linked.wait(10)
    assert linked.in_effect == ["End"]
    assert linked.loads == 1


def test_a_file_saved_without_a_change_is_not_loaded(desk: Desk) -> None:
    """Loading forgets the keys that are held, so it is not done for nothing."""
    desk.switch_on()
    desk.wait(10)
    desk.save(FIRST)
    os.utime(desk.board.path, (1, 1))
    desk.wait(30)
    assert desk.loads == 0
    assert desk.shown == []


def test_nothing_is_loaded_while_it_is_off(desk: Desk) -> None:
    """It is off until the user switches it on."""
    desk.save(SECOND)
    desk.wait(30)
    assert desk.in_effect == ["Home"]
    assert desk.loads == 0


def test_nothing_is_loaded_after_it_is_switched_off(desk: Desk) -> None:
    """Also not what was saved a moment before."""
    desk.switch_on()
    desk.save(SECOND)
    desk.wait(5)
    desk.reload.toggle()
    desk.wait(30)
    assert desk.in_effect == ["Home"]
    assert desk.loads == 0


def test_a_file_loaded_by_hand_is_not_loaded_again(desk: Desk) -> None:
    """Reload Config came first, with a file that is right and with one that is not."""
    desk.switch_on()
    for text in (SECOND, ONE_MISTAKE):
        desk.save(text)
        desk.load_by_hand()
        desk.wait(30)
    assert desk.loads == 0
    assert desk.shown == []


def test_the_other_files_of_the_folder_are_not_watched(desk: Desk) -> None:
    """They are not in use while there is a ``keymap.local.yml``."""
    desk.switch_on()
    for name in ("keymap.yml", "keymap.dev.yml"):
        desk.board.path.with_name(name).write_text(SECOND, encoding="utf-8")
    desk.wait(30)
    assert desk.loads == 0
    assert desk.shown == []


# -- a file that is not there -------------------------------------------------


def test_a_missing_file_is_waited_for(desk: Desk) -> None:
    """The engine would put the default configuration in its place."""
    desk.switch_on()
    desk.board.path.unlink()
    desk.wait(30)
    assert not desk.board.path.exists()
    assert desk.in_effect == ["Home"]
    assert desk.loads == 0
    desk.save(SECOND)
    desk.wait(10)
    assert desk.in_effect == ["End"]
    assert desk.loads == 1


def test_switching_it_on_waits_for_a_missing_file(desk: Desk) -> None:
    """The load that comes with it is made up for, even of the same content."""
    desk.board.path.unlink()
    desk.reload.toggle()
    desk.wait(30)
    assert not desk.board.path.exists()
    assert desk.loads == 0
    desk.save(FIRST)
    desk.wait(30)
    assert desk.loads == 1
    assert desk.shown == [RELOADED]


# -- an editor that saves again while the file is loaded -----------------------


def _vanish(desk: Desk, _patch: pytest.MonkeyPatch) -> None:
    """Delete the file, to put another one there a moment later."""
    desk.board.path.unlink()


def _write_a_part(desk: Desk, _patch: pytest.MonkeyPatch) -> None:
    """Begin to write over the file."""
    desk.save(PART)


def _refuse(path: Path) -> bytes:
    """Fail as Windows does while another program keeps a file to itself."""
    raise PermissionError(13, "Permission denied", str(path))


def _lock(_desk: Desk, patch: pytest.MonkeyPatch) -> None:
    """Keep the file from being read."""
    patch.setattr(Path, "read_bytes", _refuse)


Interfere = Callable[[Desk, pytest.MonkeyPatch], None]


def _once(use: Callable[[], object]) -> Callable[..., bool]:
    """Make a function that does something only when it is called first.

    Args:
        use: What to do.

    Returns:
        The function. As an answer, it tells that no key is pressed.
    """
    left = [use]

    def call(*_arguments: object) -> bool:
        """Do it, unless it is done."""
        if left:
            left.pop()()
        return False

    return call


@pytest.mark.parametrize("interfere", [_vanish, _write_a_part, _lock])
def test_nothing_happens_when_the_file_is_saved_again_before_it_is_loaded(
    desk: Desk,
    hands: Hands,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    interfere: Interfere,
) -> None:
    """The engine is not even asked: it would drop the list that is being sent."""
    assert desk.board.reload(LIST)
    hands.board = desk.board
    desk.switch_on()
    assert hands.play("+P -P") == ["Home"]
    desk.save(SECOND)
    caplog.clear()
    with monkeypatch.context() as patch:
        # keyrein looks at the keys after the file.
        change = _once(lambda: interfere(desk, patch))
        patch.setattr(desk.board.hook, "is_pressed", change)
        desk.wait(10)
        assert desk.loads == 0
        assert desk.shown == []
        assert caplog.records == []
        assert desk.board.path.exists() == (interfere is not _vanish)
        assert desk.board.tap("Q") == ["Insert"]
        assert hands.play("2000") == ["End"]
    desk.save(THIRD)
    desk.wait(10)
    assert desk.in_effect == ["Insert"]
    desk.wait(30)
    assert desk.loads == 1
    assert desk.shown == [RELOADED]


def test_loading_drops_the_list_that_is_being_sent(desk: Desk, hands: Hands) -> None:
    """It is the same as with Reload Config."""
    assert desk.board.reload(LIST)
    hands.board = desk.board
    desk.switch_on()
    hands.play("+P -P")
    desk.save(SECOND)
    desk.wait(10)
    assert desk.loads == 1
    assert hands.play("3000") == []


@pytest.mark.parametrize("interfere", [_vanish, _write_a_part, _lock])
def test_a_file_saved_again_while_the_engine_loads_it_is_left_alone(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    interfere: Interfere,
) -> None:
    """What was complete a moment before is loaded, and later what comes next.

    Neither a part of a file nor the default configuration takes its place.
    """
    desk.switch_on()
    desk.save(SECOND)
    with monkeypatch.context() as patch:
        desk.just_before_loading = _once(lambda: interfere(desk, patch))
        while not desk.loads:
            desk.wait(1)
        assert desk.board.path.exists() == (interfere is not _vanish)
        if interfere is _write_a_part:
            assert desk.board.path.read_text(encoding="utf-8") == PART
        assert desk.in_effect == ["End"]
        assert desk.shown == [RELOADED]
        assert not [each for each in caplog.records if each.levelno >= logging.ERROR]
    desk.save(THIRD)
    desk.wait(10)
    assert desk.in_effect == ["Insert"]
    desk.wait(30)
    assert desk.shown == [RELOADED] * 2


@pytest.mark.parametrize("text", [FIRST, ONE_MISTAKE])
def test_a_change_undone_before_it_is_loaded_is_not_loaded(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    """What the engine read last is in the file again, right or wrong."""
    desk.switch_on()
    desk.save(text)
    desk.load_by_hand()
    desk.save(SECOND)
    undo = _once(lambda: desk.save(text))
    monkeypatch.setattr(desk.board.hook, "is_pressed", undo)
    desk.wait(30)
    assert desk.board.path.read_text(encoding="utf-8") == text
    assert desk.loads == 0
    assert desk.shown == []


def test_the_load_of_switching_it_on_is_made_up_for(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file vanished just then, and comes back as it was."""
    vanish = _once(lambda: _vanish(desk, monkeypatch))
    monkeypatch.setattr(desk.board.hook, "is_pressed", vanish)
    desk.reload.toggle()
    assert desk.shown == []
    desk.save(FIRST)
    desk.wait(30)
    assert desk.shown == [RELOADED]


@pytest.mark.parametrize("loads_by_hand", [False, True])
def test_a_file_locked_when_it_was_saved_is_loaded_later(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, loads_by_hand: bool
) -> None:
    """Another program can keep it to itself for a moment, also from Reload Config."""
    desk.switch_on()
    desk.save(SECOND)
    with monkeypatch.context() as patch:
        _lock(desk, patch)
        desk.wait(20)
        if loads_by_hand:
            assert not desk.load_by_hand()
        desk.wait(20)
        assert desk.loads == 0
        assert desk.shown == []
    desk.wait(10)
    assert desk.in_effect == ["End"]
    desk.wait(30)
    assert desk.loads == 1


def _deny_everything(desk: Desk, patch: pytest.MonkeyPatch) -> None:
    """Refuse even to tell when the file was changed."""
    real = os.stat

    def stat(path: str | Path, **options: bool) -> os.stat_result:
        """Fail for the file, as Windows does for a folder that is locked."""
        if str(path) == str(desk.board.path):
            _refuse(desk.board.path)
        return real(path, **options)

    patch.setattr(os, "stat", stat)
    _lock(desk, patch)


def _deny_the_last_read(desk: Desk, patch: pytest.MonkeyPatch) -> None:
    """Refuse the read right before loading, and those that follow."""
    lock = _once(lambda: _lock(desk, patch))
    patch.setattr(desk.board.hook, "is_pressed", lock)


@pytest.mark.parametrize("deny", [_deny_everything, _deny_the_last_read])
@pytest.mark.parametrize("switches_on_later", [False, True])
def test_no_error_comes_out_when_access_is_denied(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    deny: Interfere,
    switches_on_later: bool,
) -> None:
    """Neither from the timer nor from the menu item; the file is loaded later."""
    if not switches_on_later:
        desk.switch_on()
    desk.save(SECOND)
    with monkeypatch.context() as patch:
        deny(desk, patch)
        if switches_on_later:
            desk.reload.toggle()
        desk.wait(20)
        assert desk.reload.is_on
        assert desk.loads == 0
        assert desk.shown == []
    desk.wait(10)
    assert desk.in_effect == ["End"]
    desk.wait(30)
    assert desk.shown == [RELOADED]


# -- keys that are held -------------------------------------------------------


@pytest.mark.parametrize("key", ["LCtrl", "Muhenkan"])
def test_loading_waits_until_a_modifier_is_released(desk: Desk, key: str) -> None:
    """Loading lets go of it, so the next Ctrl shortcut would not work."""
    assert desk.board.reload(LAYER)
    desk.switch_on()
    desk.board.down(key)
    desk.board.released.clear()
    desk.save(SECOND)
    desk.wait(10)
    desk.save(THIRD)
    desk.wait(10)
    assert desk.loads == 0
    assert desk.board.released == []
    desk.board.up(key)
    desk.wait(10)
    assert desk.in_effect == ["Insert"]
    desk.wait(30)
    assert desk.loads == 1


def test_loading_waits_until_a_tap_or_a_hold_is_decided(desk: Desk) -> None:
    """Loading would throw away the tap and the keys pressed since."""
    text = "keys: {Space: {tap: Space, hold: {layer: Move}, tapping_term: 9000}}"
    assert desk.board.reload(f"{text}\nlayers: {{Move: {{keys: {{H: Left}}}}}}")
    desk.switch_on()
    desk.board.down("Space", "X")
    desk.save(SECOND)
    desk.wait(20)
    assert desk.loads == 0
    assert desk.board.up("Space", "X") == ["Space", "X"]
    desk.wait(10)
    assert desk.in_effect == ["End"]
    assert desk.loads == 1


def test_loading_waits_for_a_modifier_only_windows_knows_of(desk: Desk) -> None:
    """The hook was not there when the key was pressed."""
    desk.switch_on()
    desk.board.hook.uninstall()
    desk.board.down("RShift")
    desk.save(SECOND)
    desk.wait(20)
    assert desk.loads == 0
    desk.board.up("RShift")
    desk.wait(10)
    assert desk.loads == 1


@pytest.mark.parametrize("key", ["LCtrl", "Muhenkan"])
def test_a_modifier_released_after_the_hook_was_switched_off_is_not_waited_for(
    desk: Desk, key: str
) -> None:
    """The engine takes it for held, and hears of no key that would end that."""
    assert desk.board.reload(LAYER)
    desk.switch_on()
    desk.board.down(key)
    desk.board.hook.uninstall()
    desk.board.up(key)
    desk.save(SECOND)
    desk.wait(10)
    assert desk.shown == [RELOADED]


def test_switching_it_on_with_a_modifier_held_loads_after_the_release(
    desk: Desk,
) -> None:
    """Reload Config does not make up for it: that one shows no result."""
    desk.board.down("LCtrl")
    desk.reload.toggle()
    desk.wait(20)
    assert desk.loads == 0
    desk.board.up("LCtrl")
    assert desk.load_by_hand()
    desk.wait(10)
    assert desk.shown == [RELOADED]
    desk.wait(30)
    assert desk.loads == 1


def test_switching_it_off_forgets_the_load_that_waits(desk: Desk) -> None:
    """Switched on by mistake with a key held, it does nothing after all."""
    desk.board.down("LCtrl")
    desk.reload.toggle()
    desk.reload.toggle()
    desk.board.up("LCtrl")
    desk.wait(30)
    assert desk.loads == 0


# -- standing aside -----------------------------------------------------------


def _save_twice(desk: Desk) -> None:
    """Save two contents, each for long enough to be loaded."""
    desk.save(SECOND)
    desk.wait(20)
    desk.save(THIRD)


def _switch_on_and_save(desk: Desk) -> None:
    """Switch it on while the dev keyrein runs."""
    desk.reload.toggle()
    desk.save(THIRD)
    desk.reload.toggle()


def _switch_on_only(desk: Desk) -> None:
    """Switch it on while the dev keyrein runs, with the file as it was."""
    desk.reload.toggle()
    desk.reload.toggle()


@pytest.mark.parametrize(
    ("use", "loads", "in_effect"),
    [
        (_save_twice, 1, ["Insert"]),
        (_switch_on_and_save, 1, ["Insert"]),
        (_switch_on_only, 1, ["Home"]),
        (lambda _desk: None, 0, ["Home"]),
    ],
)
def test_the_everyday_keyrein_loads_when_the_dev_one_ends(
    desk: Desk, use: Callable[[Desk], None], loads: int, in_effect: list[str]
) -> None:
    """A balloon meanwhile would be taken for one of the dev keyrein."""
    desk.switch_on()
    desk.dev_runs = True
    desk.wait(10)
    use(desk)
    desk.wait(20)
    assert desk.loads == 0
    assert desk.shown == []
    desk.dev_runs = False
    desk.wait(10)
    assert desk.shown == [RELOADED] * loads
    assert desk.in_effect == in_effect
    desk.wait(30)
    assert desk.loads == loads
    assert desk.shown == [RELOADED] * loads


# -- the result ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "text"),
    [
        (ONE_MISTAKE.encode(), "Config not reloaded: 1 mistake (see the console)"),
        (b"keys: {P: [", "Config not reloaded: 1 mistake (see the console)"),
        (b"keys: {P: \xff}", "Config not reloaded: 1 mistake (see the console)"),
        (THREE_MISTAKES.encode(), "Config not reloaded: 3 mistakes (see the console)"),
    ],
)
def test_mistakes_are_counted_and_the_file_is_not_tried_again(
    desk: Desk, content: bytes, text: str
) -> None:
    """The assignments before stay in effect until the file is saved again."""
    desk.switch_on()
    desk.board.path.write_bytes(content)
    desk.wait(30)
    assert desk.shown == [("keyrein", text, 4)]
    assert desk.loads == 1
    assert desk.in_effect == ["Home"]
    desk.save(SECOND)
    desk.wait(10)
    assert desk.shown[1:] == [RELOADED]
    assert desk.in_effect == ["End"]


def _refuse_the_tables(patch: pytest.MonkeyPatch) -> str:
    """Have Windows refuse something else that loading needs."""

    def refuse(_tables: KeyTables) -> None:
        """Fail as Windows does."""
        raise PermissionError(13, "Permission denied")

    patch.setattr(KeyTables, "define", refuse)
    return SECOND


@pytest.mark.parametrize(
    "prepare",
    [
        _refuse_the_tables,
        lambda _patch: "keys: " + "[" * 5000,
        lambda _patch: "settings: {tapping_term: " + "1" * 5000 + "}",
    ],
)
def test_a_failure_that_is_no_mistake_has_no_number(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    prepare: Callable[[pytest.MonkeyPatch], str],
) -> None:
    """Such as access denied to something else, or lists too deep and numbers too long."""
    desk.switch_on()
    desk.save(prepare(monkeypatch))
    desk.wait(30)
    assert desk.shown == [("keyrein", "Config not reloaded (see the console)", 4)]
    assert desk.loads == 1
    assert desk.in_effect == ["Home"]


def test_loading_by_hand_shows_nothing(desk: Desk) -> None:
    """Reload Config works as before, also while this is on."""
    desk.switch_on()
    desk.save(SECOND)
    assert desk.load_by_hand()
    desk.save(ONE_MISTAKE)
    assert not desk.load_by_hand()
    assert desk.shown == []


# -- the menu -----------------------------------------------------------------


def _items(console: ConsoleWindow) -> list[MenuItem]:
    """List what the tray menu offers now, without the separators."""
    menu = console.backend.tray_calls[-1][1]
    return [item for item in menu.items if isinstance(item, MenuItem)]


def _item(console: ConsoleWindow) -> MenuItem:
    """Find the item that switches it on, which is right below Reload Config."""
    items = _items(console)
    labels = [item.label for item in items]
    item = items[labels.index("Reload Config") + 1]
    assert item.label == "Reload Config on Save"
    return item


def test_the_choice_in_the_menu_is_kept_for_the_next_start(
    keyboard: Callable[[str], Keyboard], run_console: Callable[..., None]
) -> None:
    """It is off at first, and shows a tick while it is on."""
    ticks = []

    def choose(console: ConsoleWindow) -> None:
        """Note the tick before and after the item is chosen."""
        ticks.append(_item(console).is_checked())
        _item(console).on_select()
        ticks.append(_item(console).is_checked())

    for _start in range(3):
        run_console(keyboard(FIRST), choose)
    assert ticks == [False, True, True, False, False, True]


def test_switching_it_on_loads_what_was_saved_before(desk: Desk) -> None:
    """The user does not have to choose Reload Config first."""
    desk.save(SECOND)
    desk.reload.toggle()
    assert desk.in_effect == ["End"]
    desk.wait(30)
    assert desk.loads == 1
    assert desk.shown == [RELOADED]


def test_it_goes_on_after_a_start_without_loading_again(desk: Desk) -> None:
    """The start has loaded the file, so only what is saved later is loaded."""
    desk.switch_on()
    desk.start_again()
    assert desk.reload.is_on
    desk.wait(30)
    assert desk.loads == 0
    desk.save(SECOND)
    desk.wait(10)
    assert desk.loads == 1


def test_the_running_app_loads_a_saved_file(
    keyboard: Callable[[str], Keyboard],
    run_console: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The timer of the console looks at the file, once the menu item is chosen."""
    monkeypatch.setattr(reload_on_save, "_INTERVAL", 0)
    board = keyboard(FIRST)

    def use(console: ConsoleWindow) -> None:
        """Switch it on, save, and let the timer go off."""
        _item(console).on_select()
        board.path.write_text(SECOND, encoding="utf-8")
        for _tick in range(3):
            console._on_pump_tick()
        assert board.tap("P") == ["End"]

    with caplog.at_level(logging.DEBUG, logger="keyhac.Console"):
        run_console(board, use)
    assert "state listener failed" not in caplog.text
