"""The everyday keyrein leaving the keys alone while the dev one runs."""

import dataclasses
import signal
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from puikit.backends.memory_backend import MemoryBackend

from keyhac import main as main_module
from keyhac.core.keymap import Keymap
from keyhac.platform.fake import FakeFocusProvider, FakeInputHook
from keyhac.platform.win.instance import acquire_instance_lock
from keyhac.ui import console as console_module
from keyhac.ui.console import ConsoleWindow
from keyrein.identity import DEV, EVERYDAY, Edition
from keyrein.stand_aside import StandAside, mutex_exists
from tests.keyrein.conftest import MutexHolder

CONFIG = """
def configure(keymap):
    keymap.define_modifier("F13", "User0")
    keymap.replace_key("F14", "X")
    table = keymap.define_keytable(focus_path_pattern="*")
    table["User0-J"] = "Left"
    table["O-F13"] = "F20"
    table["B"] = lambda: print("ran")
    table["Ctrl-Q"] = keymap.define_keytable(name="prefix")
    table["Ctrl-Q"]["C"] = "F21"
"""

F13, F14, LEFT, F20, CTRL = 0x7C, 0x7D, 0x25, 0x83, 0xA2
J, B, C, Q = (ord(letter) for letter in "JBCQ")


class _Hook(FakeInputHook):
    """A fake hook that counts how often held modifiers were let go of."""

    released = 0

    def release_stuck_modifiers(self) -> None:
        """Count the call."""
        self.released += 1

    def check_health(self) -> None:
        """Do nothing: a fake hook is never taken away."""


class Everyday:
    """An everyday keyrein on fake keys, with a switch for the dev one."""

    def __init__(self, config: Path) -> None:
        """Load the configuration; the hook is not installed yet.

        Args:
            config: Where to write the configuration.
        """
        config.write_text(CONFIG, encoding="utf-8")
        self.dev_runs = False
        self.hook = _Hook()
        self.keymap = Keymap(
            self.hook, FakeFocusProvider(), "windows", config_path=str(config)
        )
        assert self.keymap.configure()
        self.aside = StandAside(self.keymap, self.hook, lambda: self.dev_runs)  # ty: ignore[invalid-argument-type]
        self.keymap._stands_aside = self.aside.check

    def install(self) -> None:
        """Install the hook as main() does."""
        self.hook.install(
            self.keymap._on_key_event,
            self.keymap._on_hook_restored,
            self.keymap._on_mouse_event,
        )

    def press(self, *keys: int) -> list[bool]:
        """Press the keys in order and release them in reverse.

        Returns:
            Whether each event was consumed.
        """
        self.hook.sent.clear()
        events = [(key, True) for key in keys] + [
            (key, False) for key in reversed(keys)
        ]
        return [self.hook.key(key, down) for key, down in events]

    def assert_handles_keys(self) -> None:
        """Check that the layer, the replaced key, and the bound function work."""
        assert self.press(F13, J)[1] is True
        assert (LEFT, True, False) in self.hook.sent
        assert all(self.press(F14))
        assert self.press(B)[0] is True

    def assert_leaves_keys_alone(self) -> None:
        """Check that every key goes on to the application, and none is sent."""
        for keys in ((F13, J), (F13,), (F14,), (B,), (CTRL, Q), (C,)):
            assert not any(self.press(*keys))
            assert self.hook.sent == []


@pytest.fixture
def everyday(tmp_path: Path) -> Everyday:
    """Provide an everyday keyrein.

    Returns:
        With its hook not installed.
    """
    return Everyday(tmp_path / "config.py")


@pytest.fixture
def sigint() -> Iterator[None]:
    """Put back the Ctrl+C handler that main() replaces."""
    before = signal.getsignal(signal.SIGINT)
    yield
    signal.signal(signal.SIGINT, before)


def _use_through_a_switch(everyday: Everyday) -> None:
    """Check the keys before, during, and after a dev run.

    Args:
        everyday: The keyrein to check, with its hook installed.
    """
    everyday.assert_handles_keys()
    everyday.dev_runs = True
    everyday.assert_leaves_keys_alone()
    everyday.dev_runs = False
    everyday.assert_handles_keys()


class _Clipboard:
    """A clipboard that never changes."""

    def poll(self) -> bool:
        """Report no change."""
        return False


@pytest.mark.usefixtures("sigint")
def test_keys_pass_through_a_headless_run(everyday: Everyday) -> None:
    """With --no-ui, the hook is installed by the headless loop."""
    ticks: list[Callable[[], None]] = []

    def run() -> None:
        """Use the keys in place of the event loop, then fire the timer."""
        _use_through_a_switch(everyday)
        everyday.dev_runs = True
        ticks.pop()()
        assert everyday.aside.active, "the timer notices without a key"

    loop = SimpleNamespace(
        call_on_main_thread=lambda callback: callback(),
        call_later=lambda _delay, callback: ticks.append(callback),
        run=run,
    )
    everyday.keymap._clipboard_history = SimpleNamespace(flush=lambda: None)
    main_module._run_headless(
        everyday.keymap,
        everyday.hook,
        loop,
        "windows",
        _Clipboard(),
        EVERYDAY,
        everyday.aside,
    )


class _Backend(MemoryBackend):
    """A window system in memory, as large as the console expects."""

    def __init__(self, **options: object) -> None:
        """Keep the options the console asked for."""
        super().__init__(width=100, height=30)
        self.options = options


@pytest.fixture
def run_console(monkeypatch: pytest.MonkeyPatch, sigint: None) -> Callable[..., None]:
    """Provide a function that runs keyrein with its window, in memory.

    Returns:
        Runs the given function in place of the event loop, as the everyday
        edition unless told another.
    """
    monkeypatch.setattr(
        console_module, "create_backend", lambda _kind, **options: _Backend(**options)
    )

    def run(
        everyday: Everyday,
        use: Callable[[ConsoleWindow], None],
        edition: Edition = EVERYDAY,
    ) -> None:
        """Run keyrein with ``use`` in place of the event loop."""
        monkeypatch.setattr(ConsoleWindow, "run", use)
        everyday.keymap._clipboard_history = SimpleNamespace(flush=lambda: None)
        main_module._run_with_console(
            everyday.keymap,
            everyday.hook,
            "windows",
            _Clipboard(),
            None,
            edition,
            everyday.aside,
        )

    return run


def test_keys_pass_through_a_run_with_the_console(
    everyday: Everyday, run_console: Callable[..., None]
) -> None:
    """The usual start, where the window's loop runs."""
    run_console(everyday, lambda _console: _use_through_a_switch(everyday))


def test_keys_pass_through_after_the_hook_is_switched_off_and_on(
    everyday: Everyday, run_console: Callable[..., None]
) -> None:
    """The console's checkbox and the tray item install the hook themselves."""

    def use(console: ConsoleWindow) -> None:
        """Switch the hook off and on, then use the keys."""
        console._on_hook_toggle(False)
        console._on_hook_toggle(True)
        _use_through_a_switch(everyday)

    run_console(everyday, use)


def test_the_tray_says_when_the_everyday_keyrein_is_paused(
    everyday: Everyday, run_console: Callable[..., None]
) -> None:
    """The user can see why their keys do nothing, without pressing one."""

    def tooltip_after_tick(console: ConsoleWindow) -> str:
        """Let the timer fire once, and read the tooltip of the tray."""
        console._on_pump_tick()
        return console.backend.tray_calls[-1][2]

    def use(console: ConsoleWindow) -> None:
        """Read the tooltip before, during, and after a dev run."""
        assert tooltip_after_tick(console) == "keyrein"
        everyday.dev_runs = True
        assert (
            tooltip_after_tick(console)
            == "keyrein — paused while keyrein (dev) is running"
        )
        everyday.dev_runs = False
        assert tooltip_after_tick(console) == "keyrein"

    run_console(everyday, use)


def test_a_layer_held_across_the_switch_does_not_stay_on(everyday: Everyday) -> None:
    """The dev one may consume the up of a key whose down the everyday one saw."""
    everyday.install()
    everyday.hook.key(F13, True)
    everyday.dev_runs = True
    everyday.aside.check()
    everyday.dev_runs = False
    everyday.hook.sent.clear()
    assert everyday.hook.key(J, True) is False
    assert everyday.hook.sent == []


def test_releasing_a_key_held_across_the_switch_is_not_a_tap(
    everyday: Everyday,
) -> None:
    """Otherwise Muhenkan would switch the IME off when the dev one ends."""
    everyday.install()
    everyday.hook.key(F13, True)
    everyday.dev_runs = True
    everyday.aside.check()
    everyday.dev_runs = False
    everyday.hook.sent.clear()
    everyday.hook.key(F13, False)
    assert not any(vk == F20 for vk, _down, _replay in everyday.hook.sent)


def test_a_prefix_key_pressed_before_the_switch_is_forgotten(
    everyday: Everyday,
) -> None:
    """The next key after the switch is an ordinary one."""
    everyday.install()
    everyday.press(CTRL, Q)
    everyday.dev_runs = True
    everyday.aside.check()
    everyday.dev_runs = False
    assert everyday.press(C)[0] is False


def test_modifiers_windows_holds_are_let_go_of_at_both_switches(
    everyday: Everyday,
) -> None:
    """A killed dev one can leave a modifier down that nobody presses."""
    everyday.install()
    everyday.dev_runs = True
    everyday.aside.check()
    everyday.aside.check()
    assert everyday.hook.released == 1
    everyday.dev_runs = False
    everyday.aside.check()
    assert everyday.hook.released == 2


def test_no_key_is_sent_while_the_users_hook_switch_is_off(everyday: Everyday) -> None:
    """Switched off by the user, keyrein does not act on the keyboard at all."""
    everyday.dev_runs = True
    everyday.aside.check()
    assert everyday.hook.released == 0


@pytest.mark.parametrize("end", [MutexHolder.quit, MutexHolder.kill])
def test_keys_are_handled_again_however_the_dev_process_ends(
    everyday: Everyday,
    mutex_name: str,
    hold_mutex: Callable[[], MutexHolder],
    end: Callable[[MutexHolder], None],
) -> None:
    """The first key after the end is already right, with no help from the user."""
    everyday.aside._dev_is_running = lambda: mutex_exists(mutex_name)
    everyday.install()
    everyday.assert_handles_keys()
    dev = hold_mutex()
    everyday.assert_leaves_keys_alone()
    end(dev)
    everyday.assert_handles_keys()


def test_asking_for_the_mutex_does_not_keep_it_alive(mutex_name: str) -> None:
    """A handle left open would pause the everyday keyrein for good."""
    lock = acquire_instance_lock(mutex_name)
    assert lock is not None
    assert mutex_exists(mutex_name)
    lock.release()
    assert not mutex_exists(mutex_name)


@pytest.fixture
def start(monkeypatch: pytest.MonkeyPatch, mutex_name: str) -> Callable[..., int]:
    """Provide a function that starts keyrein from the command line.

    The dev edition gets a mutex of the test's own, since the real one would
    pause the keyrein in use on this PC.

    Returns:
        Takes the arguments and returns the exit code.
    """
    monkeypatch.setattr("keyhac.tls.use_os_trust_store", lambda: None)
    monkeypatch.setattr(
        main_module, "DEV", dataclasses.replace(DEV, mutex_name=mutex_name)
    )

    def run(*arguments: str) -> int:
        """Start keyrein as if from the command line."""
        monkeypatch.setattr("sys.argv", ["keyrein", *arguments])
        return main_module.main()

    return run


def test_a_second_dev_keyrein_does_not_start(
    start: Callable[..., int],
    hold_mutex: Callable[[], MutexHolder],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Two of them would fight over every key."""
    hold_mutex()
    assert start("--dev", "--no-ui") == 1
    assert "keyrein (dev) is already running." in caplog.text


def test_dev_and_everyday_do_not_stop_each_other(mutex_name: str) -> None:
    """Each takes its own mutex, so holding one leaves the other free."""
    assert DEV.mutex_name != EVERYDAY.mutex_name
    everyday = acquire_instance_lock(mutex_name)
    dev = acquire_instance_lock(f"{mutex_name}.Dev")
    assert everyday is not None
    assert dev is not None
    assert acquire_instance_lock(mutex_name) is None
    dev.release()
    everyday.release()


def test_keyrein_without_its_configuration_says_so_and_does_not_start(
    start: Callable[..., int],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """There is no configuration to run."""
    monkeypatch.setattr("keyrein.locations.CONFIG_DIR", tmp_path)
    assert start("--dev", "--no-ui") == 2
    assert "keyrein needs its shared configuration" in caplog.text


def test_the_dev_keyrein_looks_different_from_the_everyday_one(
    everyday: Everyday, run_console: Callable[..., None]
) -> None:
    """Both windows and both tray icons are on the screen together."""
    seen: dict[str, tuple] = {}

    def look(console: ConsoleWindow) -> None:
        """Note the title, the icon, and the quit item, by tooltip."""
        console._on_pump_tick()
        _title, menu, tooltip, image = console.backend.tray_calls[-1]
        seen[tooltip] = (console.backend.options["title"], image, menu.items[-1].label)

    for edition in (EVERYDAY, DEV):
        run_console(everyday, look, edition)
    assert seen["keyrein"][0] == "keyrein"
    assert seen["keyrein (dev)"][0] == "keyrein (dev)"
    assert seen["keyrein"][1] != seen["keyrein (dev)"][1]
    assert seen["keyrein"][2] == "Quit keyrein"
    assert seen["keyrein (dev)"][2] == "Quit keyrein (dev)"
