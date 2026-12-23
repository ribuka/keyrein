"""The default configuration does what Keyhac's own default configuration does."""

from collections.abc import Callable, Sequence
from concurrent.futures import Future
from pathlib import Path

import pytest

import keyhac
from desktop_io.action import ThreadedAction
from desktop_io.const import MODKEY_USER_ALL
from desktop_io.key import KeyTable
from desktop_io.platform.base import Focus
from keyhac import InputText
from keyhac.core.clipboard_history import ClipboardHistory
from keyhac.core.keymap import Keymap
from keyhac.core.source import CandidateSource
from keyhac.platform.fake import FakeImeProvider
from keyrein import engine_actions, locations
from tests.keyrein.conftest import Desktop, FakeWindow, Keyboard

UPSTREAM = Path(keyhac.__file__).parent / "_config.py"

FOCUSES = {
    "no app of the file": Focus("testapp", 1, "Test", "Test", "/testapp/Test(Test)"),
    "browser": Focus("chrome", 1, "Tab", "Chrome_WidgetWin_1", "/chrome/Chrome(Tab)"),
    "notepad": Focus("notepad", 1, "a.txt", "Edit", "/notepad/Notepad(a.txt)"),
    "input field": Focus(
        "testapp", 1, "Open", "#32770", "/testapp/#32770(Open)/Edit(Name)"
    ),
    "terminal": Focus(
        "WindowsTerminal", 1, "pwsh", "CASCADIA", "/WindowsTerminal/X(pwsh)"
    ),
}
#: Examples of how to write Python, which a YAML file cannot call.
ONLY_IN_PYTHON = {"D-User0-H", "D-User0-Y"}


class _AtOnce:
    """In place of the threads of the actions: what is started is done on return."""

    @staticmethod
    def submit(work: Callable[[], object]) -> Future[object]:
        """Do it."""
        done: Future[object] = Future()
        done.set_result(work())
        return done


class _Loaded:
    """A configuration in effect in one window, and what its assignments do."""

    def __init__(self, folder: Path, config: Path, focus: Focus) -> None:
        """Load a copy of a configuration.

        Args:
            folder: Where to put the copy.
            config: The configuration.
            focus: The window.
        """
        path = folder / config.name
        path.write_text(
            "" if config.suffix == ".yml" else "def configure(keymap): pass"
        )
        self.board = Keyboard(path)
        keymap = self.keymap = self.board.keymap
        self._effects: list[object] = []
        keymap._clipboard_history = ClipboardHistory(None, str(folder / "history.json"))
        self._window = FakeWindow("testapp", "Test")
        keymap.window_provider = Desktop(self._window)
        keymap.ime_provider = FakeImeProvider(False)
        keymap.pop_balloon = lambda _name, text, seconds: self._effects.append(
            ("balloon", text, seconds)
        )
        keymap._focus_provider.focus = focus
        assert self.board.reload(config.read_text(encoding="utf-8"))
        keymap.read_focus()

    def assignments(self) -> dict[str, object]:
        """Describe all that is in effect.

        Returns:
            By key: what it does; None for the examples of Python, which are not run.
        """
        table = self.keymap._effective_keytable()
        return {
            str(key): None if str(key) in ONLY_IN_PYTHON else self._describe(value)
            for key, value in table.items()
        }

    def _describe(self, action: object) -> object:
        """Describe an assignment so that the same ones are equal.

        Keyhac's actions are described by their class and arguments. The others are
        done, and what comes of it is the description.
        """
        if isinstance(action, KeyTable):
            return {
                str(key): self._describe(value) for key, value in action.table.items()
            }
        if type(action).__module__.startswith("keyhac.") and not isinstance(
            action, InputText
        ):
            return _arguments(action)
        return self._done(action)

    def _done(self, action: object) -> list[object]:
        """Carry out an assignment, and list what comes of it."""
        self._effects.clear()
        self._window.done.clear()
        self.board.hook.received.clear()
        ime = self.keymap.ime_provider
        before = ime.get_status()
        if callable(action):
            action()
        else:
            with self.keymap.get_input_context() as context:
                for key in [action] if isinstance(action, str) else action:
                    context.send_key(key)
        if ime.get_status() != before:
            self._effects.append(("ime", ime.get_status()))
        return [*self.board.hook.received, *self._window.done, *self._effects]


def _arguments(value: object) -> object:
    """Describe a value by its class and what it holds, down to plain values."""
    if isinstance(value, (list, tuple)):
        return [_arguments(item) for item in value]
    is_ours = type(value).__module__.startswith("keyhac.")
    if is_ours or isinstance(value, CandidateSource):
        # OpenWindows is the one source that keeps the engine; it is compared below.
        held = {
            name: item
            for name, item in vars(value).items()
            if item is not None and not isinstance(item, Keymap)
        }
        if "snippets" in held:  # (icon, text) is short for (icon, text, text)
            held["snippets"] = [(*item[:2], item[-1]) for item in held["snippets"]]
        return type(value).__name__, {
            name: _arguments(item) for name, item in held.items()
        }
    return getattr(value, "__qualname__", value)


@pytest.fixture
def load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[[Path, str], _Loaded]:
    """Provide a function that loads a configuration in a window.

    Only the one loaded last can be asked: Keyhac's actions use the latest engine.

    Returns:
        Takes the configuration and the name of the window in ``FOCUSES``.
    """
    monkeypatch.setattr(ThreadedAction, "thread_pool", _AtOnce)
    return lambda config, focus: _Loaded(tmp_path, config, FOCUSES[focus])


Load = Callable[[Path, str], _Loaded]


@pytest.mark.parametrize("focus", FOCUSES)
def test_the_assignments_are_those_of_keyhac(load: Load, focus: str) -> None:
    """In each kind of window. A change that comes with an update of Keyhac shows here."""
    theirs = load(UPSTREAM, focus).assignments()
    ours = load(locations.shared_config(), focus).assignments()
    assert ours | dict.fromkeys(ONLY_IN_PYTHON) == theirs
    assert not {*ours} & ONLY_IN_PYTHON


def test_the_replaced_keys_and_the_layer_key_are_those_of_keyhac(load: Load) -> None:
    """Also the codes the Windows keys are replaced with."""

    def keys(config: Path) -> tuple[dict[int, int], Sequence[int]]:
        """List the replaced keys, and the keys that are a user modifier."""
        keymap = load(config, "browser").keymap
        modifiers = keymap._vk_mod_map.items()
        return keymap._vk_vk_map, [vk for vk, mod in modifiers if mod & MODKEY_USER_ALL]

    assert keys(locations.shared_config()) == keys(UPSTREAM)


def test_the_clipboard_settings_are_those_of_keyhac(load: Load) -> None:
    """The number of items and the size of one."""

    def settings(config: Path) -> tuple[int, int]:
        """Read them back."""
        history = load(config, "browser").keymap.clipboard_history
        return history.max_items, history.max_data_size

    assert settings(locations.shared_config()) == settings(UPSTREAM) == (500, 10485760)


def test_the_windows_to_choose_from_are_those_of_keyhac(load: Load) -> None:
    """Keyhac's configuration has a class of its own for this list; so has keyrein."""

    def rows(config: Path) -> list[tuple[str, str]]:
        """List what the page Click shows of the windows."""
        table = load(config, "browser").keymap._effective_keytable()
        pages = next(value for key, value in table.items() if str(key) == "D-User0-P")
        source = next(
            source
            for source in pages._pages[2].sources
            if type(source).__name__ == engine_actions.OpenWindows.__name__
        )
        assert source.name == "Window"
        return [(row.icon, row.display) for row in source.candidates()]

    assert (
        rows(locations.shared_config()) == rows(UPSTREAM) == [("🪟", "testapp — Test")]
    )
