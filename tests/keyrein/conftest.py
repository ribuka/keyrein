"""Shared setup for keyrein's tests.

A mutex another process holds, a fake keyboard, and a run with its window in memory.
"""

import os
import signal
import subprocess
import sys
import uuid
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Protocol

import pytest
from puikit.backends.memory_backend import MemoryBackend

from desktop_io.platform.base import Window, WindowProvider
from desktop_io.vk import get_key_names
from keyhac import main as main_module
from keyhac.core.clipboard_history import ClipboardHistory
from keyhac.core.keymap import Keymap
from keyhac.core.memory_report import MemoryReporter
from keyhac.core.settings import Settings
from keyhac.platform.fake import FakeFocusProvider, FakeInputHook
from keyhac.ui import console as console_module
from keyhac.ui import runtime
from keyhac.ui.console import ConsoleWindow
from keyrein import engine_timer, key_presses, toggle_ime
from keyrein.identity import EVERYDAY, Edition
from keyrein.stand_aside import StandAside

_HOLD_MUTEX = """
import os, sys
from keyhac.platform.win.instance import acquire_instance_lock
lock = acquire_instance_lock(sys.argv[1])
print(os.getpid() if lock else "taken", flush=True)
sys.stdin.read()
"""


class MutexHolder:
    """Another process that holds a named mutex, as a running keyrein does."""

    def __init__(self, name: str) -> None:
        """Start the process, and return once it holds the mutex.

        Args:
            name: The name of the mutex.
        """
        self._process = subprocess.Popen(
            [sys.executable, "-c", _HOLD_MUTEX, name],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        assert self._process.stdout is not None
        self._pid = int(self._process.stdout.readline())

    def quit(self) -> None:
        """End the process the normal way, and wait for it."""
        self._process.communicate()

    def kill(self) -> None:
        """End the process with no chance to clean up, and wait for it."""
        # Not Popen.kill(): a venv's python.exe only launches the real one.
        os.kill(self._pid, signal.SIGTERM)
        self._process.communicate()


@pytest.fixture
def mutex_name() -> str:
    """Name a mutex no running keyrein uses.

    Returns:
        A name of this test's own.
    """
    return f"keyrein.pytest.{uuid.uuid4()}"


@pytest.fixture
def hold_mutex(mutex_name: str) -> Iterator[Callable[[], MutexHolder]]:
    """Provide a function that starts a process holding the mutex.

    Yields:
        Starts one. Those left running are ended after the test.
    """
    started: list[MutexHolder] = []

    def hold() -> MutexHolder:
        """Start one, and keep it to be ended after the test."""
        started.append(MutexHolder(mutex_name))
        return started[-1]

    yield hold
    for holder in started:
        holder.quit()


class _Application(FakeInputHook):
    """A fake Japanese keyboard that also notes what the application gets.

    Attributes:
        received: Each key pressed, with the modifiers held for it, such as
            ``Shift-Left``, and each text typed, in quotes.
        released: Each key released, including one it did not see pressed.
        held: The keys the application takes for held down.
    """

    def __init__(self) -> None:
        """Start with no key held."""
        super().__init__("jis")
        self.received: list[str] = []
        self.released: list[str] = []
        self.held: set[str] = set()

    def _receive(self, code: int, down: bool) -> None:
        """Note a key event that reaches the application."""
        names = get_key_names()
        name = names.vk_to_str(code)
        if not down:
            self.held.discard(name)
            self.released.append(name)
            return
        self.held.add(name)
        if code not in names.modifier_vk_map:
            modifiers = {
                held.lstrip("LR")
                for held in self.held
                if names.str_to_vk(held) in names.modifier_vk_map
            }
            self.received.append("-".join([*sorted(modifiers), name]))

    def send(self, events: Sequence[tuple[int, bool]], replay: bool = False) -> None:
        """Note the keys keyrein sends; those of a macro go through keyrein first."""
        if replay:
            for code, down in events:
                self.sent.append((code, down, replay))
                self.key(code, down, "replay")
            return
        for code, down in events:
            self._receive(code, down)
        super().send(events, replay)

    def check_health(self) -> None:
        """Do nothing: a fake hook is never taken away."""

    def release_stuck_modifiers(self) -> None:
        """Do nothing: no key is held that keyrein does not know of."""

    def is_pressed(self, vk: int) -> bool:
        """Tell what Windows would: a press keyrein took is not known to it."""
        return get_key_names().vk_to_str(vk) in self.held

    def send_text(self, s: str) -> None:
        """Note the text keyrein types."""
        self.received.append(repr(s))
        super().send_text(s)

    def key(self, vk: int, down: bool, kind: str = "real") -> bool:
        """Press or release a key, and note it unless keyrein takes it."""
        consumed = self.installed and super().key(vk, down, kind)
        if not consumed:
            self._receive(vk, down)
        return consumed


class FakeWindow(Window):
    """A window that notes what is done to it.

    Attributes:
        done: What was done, in order.
    """

    def __init__(self, app_name: str, title: str) -> None:
        """Open it.

        Args:
            app_name: The application.
            title: Its title.
        """
        self._app_name = app_name
        self._title = title
        self.done: list[str] = []

    @property
    def title(self) -> str:
        """The title."""
        return self._title

    @property
    def app_name(self) -> str:
        """The application."""
        return self._app_name

    @property
    def pid(self) -> int:
        """The same process for all."""
        return 1

    def get_frame(self) -> tuple[float, float, float, float]:
        """Give the place, which never changes."""
        return 0, 0, 800, 600

    def set_frame(
        self, x: float, y: float, w: float | None = None, h: float | None = None
    ) -> bool:
        """Note where it would go."""
        self.done.append(f"moved to {x}, {y}, {w}, {h}")
        return True

    def activate(self) -> bool:
        """Note it."""
        self.done.append("activated")
        return True

    def minimize(self) -> bool:
        """Note it."""
        self.done.append("minimized")
        return True


class Desktop(WindowProvider):
    """Windows on one screen, the first of them in front."""

    def __init__(self, *windows: Window) -> None:
        """Put them there.

        Args:
            *windows: The windows.
        """
        self._windows = windows

    def get_active_window(self) -> Window | None:
        """Give the one in front."""
        return self._windows[0] if self._windows else None

    def list_windows(self) -> list[Window]:
        """Give all of them."""
        return list(self._windows)

    def screen_frames(self) -> list[tuple[float, float, float, float]]:
        """Give one screen."""
        return [(0, 0, 1920, 1080)]

    def screen_work_frames(self) -> list[tuple[float, float, float, float]]:
        """Give the screen without the taskbar."""
        return [(0, 0, 1920, 1040)]

    def window_frames(self) -> list[tuple[float, float, float, float]]:
        """Give the places of the windows."""
        return [frame for window in self._windows if (frame := window.get_frame())]


class Keyboard:
    """keyrein with a key assignment file, between a keyboard and an application.

    Attributes:
        aside: Stands aside for the dev keyrein; None when nothing does.
    """

    aside: StandAside | None = None

    def __init__(self, path: Path, template: Path | None = None) -> None:
        """Load the file, and handle keys from then on even when that failed.

        Args:
            path: The file.
            template: What a missing file is copied from.
        """
        self.path = path
        self.hook = _Application()
        self.keymap = Keymap(
            self.hook,
            FakeFocusProvider(),
            "windows",
            config_path=str(path),
            template_path=str(template) if template else None,
        )
        self.loaded = self.keymap.configure()
        self.hook.install(
            self.keymap._on_key_event,
            self.keymap._on_hook_restored,
            self.keymap._on_mouse_event,
        )

    @property
    def held(self) -> set[str]:
        """The keys the application takes for held down."""
        return self.hook.held

    @property
    def released(self) -> list[str]:
        """The keys the application was told were released, in order."""
        return self.hook.released

    def reload(self, text: str) -> bool:
        """Write the file anew and load it.

        Args:
            text: Its new content.

        Returns:
            Whether it loaded.
        """
        self.path.write_text(text, encoding="utf-8")
        return self.keymap.configure()

    def down(self, *keys: str) -> list[str]:
        """Press keys in order.

        Args:
            *keys: Their names.

        Returns:
            What the application got meanwhile: each key pressed, with the
            modifiers held for it, and each text typed, in quotes.
        """
        return self._move(keys, down=True)

    def up(self, *keys: str) -> list[str]:
        """Release keys in order.

        Args:
            *keys: Their names.

        Returns:
            What the application got meanwhile, as `down` gives it.
        """
        return self._move(keys, down=False)

    def tap(self, *keys: str) -> list[str]:
        """Press keys in order, and release them in reverse.

        Args:
            *keys: Their names; all but the last are held for the last.

        Returns:
            What the application got meanwhile, as `down` gives it.
        """
        return self.down(*keys) + self.up(*reversed(keys))

    def _move(self, keys: Sequence[str], *, down: bool) -> list[str]:
        """Press or release keys, and return what the application got."""
        self.hook.received.clear()
        for key in keys:
            self.hook.key(get_key_names().str_to_vk(key), down)
        return list(self.hook.received)


def _reload(board: Keyboard) -> None:
    """Load the same file again."""
    assert board.keymap.configure()


def _fail_to_reload(board: Keyboard) -> None:
    """Load a file with a mistake."""
    assert not board.reload("keys: {P: Hoome}")


def _unhook(board: Keyboard) -> None:
    """Take the keyboard hook out."""
    board.hook.uninstall()


def hook_again(board: Keyboard) -> None:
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


#: What ends every wait of the engine without doing what was waited for.
INTERRUPTIONS = [
    _reload,
    _fail_to_reload,
    _unhook,
    hook_again,
    lambda board: _stand_aside(board, notice=True),
    lambda board: _stand_aside(board, notice=False),
]


class Clock:
    """The clock that times the presses of keys. It moves when it is told to.

    Attributes:
        now: The time in seconds.
    """

    now = 100.0

    def monotonic_ns(self) -> int:
        """Tell the time in nanoseconds."""
        return round(self.now * 1_000_000_000)


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """Stop the clock, also where a test does not ask: a slow machine taps too long.

    Returns:
        The clock.
    """
    stopped = Clock()
    monkeypatch.setattr(key_presses, "time", stopped)
    return stopped


@pytest.fixture(autouse=True)
def stop_memory_history(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Stop the memory history that a test's tray menu started.

    A thread left behind counts every object of the process a minute later. Several
    at once made a test that ran at that moment time out.
    """
    started: list[MemoryReporter] = []
    start_history = MemoryReporter.start_history

    def start(reporter: MemoryReporter) -> None:
        """Start as usual, and remember what to stop."""
        started.append(reporter)
        start_history(reporter)

    monkeypatch.setattr(MemoryReporter, "start_history", start)
    yield
    for reporter in started:
        reporter.close()


@pytest.fixture
def keyboard(tmp_path: Path) -> Iterator[Callable[[str], Keyboard]]:
    """Provide a function that starts keyrein with a key assignment file.

    Yields:
        Takes the content of the file, which must be right. When the test is
        over, no key may be left held down in the application.
    """
    started: list[Keyboard] = []

    def start(text: str) -> Keyboard:
        """Write the file and load it."""
        path = tmp_path / "keymap.local.yml"
        path.write_text(text, encoding="utf-8")
        started.append(Keyboard(path))
        assert started[-1].loaded
        return started[-1]

    yield start
    for board in started:
        assert board.held == set()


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

    def ring_early(self) -> list[str]:
        """Call the timers that wait, before their time.

        Returns:
            What the application got.
        """
        self.board.hook.received.clear()
        for timer in [each for each in self._timers if each.waits]:
            timer.waits = False
            timer.function()
        return list(self.board.hook.received)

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
def toggled(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """List the IMEs that are toggled.

    Returns:
        The list, which grows.
    """
    asked: list[object] = []
    toggler = SimpleNamespace(request=asked.append)
    monkeypatch.setattr(toggle_ime, "_toggler", toggler)
    return asked


@pytest.fixture
def hands(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> Hands:
    """Provide hands that also move the timers of the engine.

    Returns:
        The hands, to be given a keyboard.
    """
    made = Hands(clock)
    monkeypatch.setattr(engine_timer, "threading", SimpleNamespace(Timer=made.timer))
    return made


@pytest.fixture
def symlinks_allowed(tmp_path: Path) -> None:
    """Skip where Windows does not let this user make symbolic links."""
    try:
        (tmp_path / "probe").symlink_to(tmp_path)
    except OSError:
        pytest.skip("symbolic links need developer mode or administrator rights")


@pytest.fixture
def sigint() -> Iterator[None]:
    """Put back the Ctrl+C handler that main() replaces."""
    before = signal.getsignal(signal.SIGINT)
    yield
    signal.signal(signal.SIGINT, before)


class UnchangedClipboard:
    """A clipboard that never changes."""

    def poll(self) -> bool:
        """Report no change."""
        return False


class _Backend(MemoryBackend):
    """A window system in memory, as large as the console expects."""

    def __init__(self, **options: object) -> None:
        """Keep the options the console asked for."""
        super().__init__(width=100, height=30)
        self.options = options


class Engine(Protocol):
    """What runs behind the window.

    Attributes:
        keymap: The engine.
        hook: Its keyboard hook.
        aside: Stands aside for the dev keyrein; None for that one itself.
    """

    keymap: Keymap
    hook: FakeInputHook
    aside: StandAside | None


@pytest.fixture
def run_console(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, sigint: None
) -> Callable[..., None]:
    """Provide a function that runs keyrein with its window, in memory.

    Returns:
        Runs the given function in place of the event loop, as the everyday
        edition unless told another. Every run in a test has the same settings.
    """
    monkeypatch.setattr(
        console_module, "create_backend", lambda _kind, **options: _Backend(**options)
    )
    # The run leaves its window behind here; the tests that follow have none.
    for name in ("backend", "settings", "appearance"):
        monkeypatch.setattr(runtime, name, getattr(runtime, name))

    def run(
        engine: Engine,
        use: Callable[[ConsoleWindow], None],
        edition: Edition = EVERYDAY,
    ) -> None:
        """Run keyrein with ``use`` in place of the event loop."""
        monkeypatch.setattr(ConsoleWindow, "run", use)
        engine.keymap._clipboard_history = ClipboardHistory(
            None, str(tmp_path / "data" / "clipboard.json")
        )
        main_module._run_with_console(
            engine.keymap,
            engine.hook,
            "windows",
            UnchangedClipboard(),
            Settings(str(tmp_path / "data" / "settings.json")),
            edition,
            engine.aside,
        )

    return run
