"""The default configuration does what Keyhac's own does, but for the clipboard history."""

import threading
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

import keyhac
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
#: The setting that keeps the items of a list apart.
PAUSE = "delay_between_keys: 30"
#: What the comments of the default configuration say to change for the history.
TURNING_THE_HISTORY_ON = {
    "  max_items: 0\n": "  max_items: 500\n",
    "# V: {show: clipboard_history}": "V: {show: clipboard_history}",
    "# Ctrl-V: {show: clipboard_tools}": "Ctrl-V: {show: clipboard_tools}",
    "Paste: [snippets]": "Paste: [clipboard_history, snippets, clipboard_tools]",
}
#: Examples of how to write Python, which a YAML file cannot call.
ONLY_IN_PYTHON = {"D-User0-H", "D-User0-Y"}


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
        text = config.read_text(encoding="utf-8")
        if config.suffix == ".yml":
            # The assignments are done one after another, and compared at once.
            assert text.count(PAUSE) == 1
            text = text.replace(PAUSE, "delay_between_keys: 0")
        assert self.board.reload(text)
        self.board.tap("F24")  # not assigned; this tells the engine the window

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
            others = {*threading.enumerate()}
            action()
            for started in {*threading.enumerate()} - others:
                started.join()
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
def load(tmp_path: Path) -> Callable[[Path, str], _Loaded]:
    """Provide a function that loads a configuration in a window.

    Only the one loaded last can be asked: Keyhac's actions use the latest engine.

    Returns:
        Takes the configuration and the name of the window in ``FOCUSES``.
    """
    return lambda config, focus: _Loaded(tmp_path, config, FOCUSES[focus])


Load = Callable[[Path, str], _Loaded]


@pytest.fixture
def with_history(tmp_path: Path) -> Path:
    """Write the default configuration with the clipboard history turned on.

    Returns:
        The file.
    """
    text = locations.shared_config().read_text(encoding="utf-8")
    for written, changed in TURNING_THE_HISTORY_ON.items():
        assert text.count(written) == 1
        text = text.replace(written, changed)
    path = tmp_path / "with_history" / "keymap.yml"  # `_Loaded` makes a copy beside it
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("focus", FOCUSES)
def test_with_the_history_the_assignments_are_those_of_keyhac(
    load: Load, with_history: Path, focus: str
) -> None:
    """In each kind of window. A change that comes with an update of Keyhac shows here."""
    theirs = load(UPSTREAM, focus).assignments()
    ours = load(with_history, focus).assignments()
    assert ours | dict.fromkeys(ONLY_IN_PYTHON) == theirs
    assert not {*ours} & ONLY_IN_PYTHON


@pytest.mark.parametrize("focus", FOCUSES)
def test_only_what_needs_the_history_is_left_out(
    load: Load, with_history: Path, focus: str
) -> None:
    """Two keys, and two of the three lists of the page Paste."""
    full = load(with_history, focus).assignments()
    ours = load(locations.shared_config(), focus).assignments()
    assert {*full} - {*ours} == {"D-User0-V", "D-Ctrl-User0-V"}
    assert {key for key in ours if ours[key] != full[key]} == {"D-User0-P"}


def test_without_the_history_the_page_paste_has_the_snippets_only(load: Load) -> None:
    """The other two pages are as with it."""

    def pages(config: Path) -> list[tuple[str, list[str]]]:
        """List the pages, each with its lists."""
        table = load(config, "browser").keymap._effective_keytable()
        action = next(value for key, value in table.items() if str(key) == "D-User0-P")
        return [
            (page.name, [type(source).__name__ for source in page.sources])
            for page in action._pages
        ]

    run, (name, lists), click = pages(UPSTREAM)
    assert lists == ["ClipboardHistorySource", "SnippetsSource", "ClipboardToolsSource"]
    assert pages(locations.shared_config()) == [run, (name, ["SnippetsSource"]), click]


def test_the_replaced_keys_and_the_layer_key_are_those_of_keyhac(load: Load) -> None:
    """Also the codes the Windows keys are replaced with."""

    def keys(config: Path) -> tuple[dict[int, int], Sequence[int]]:
        """List the replaced keys, and the keys that are a user modifier."""
        keymap = load(config, "browser").keymap
        modifiers = keymap._vk_mod_map.items()
        return keymap._vk_vk_map, [vk for vk, mod in modifiers if mod & MODKEY_USER_ALL]

    assert keys(locations.shared_config()) == keys(UPSTREAM)


def test_the_history_is_off_and_has_the_limits_of_keyhac_when_turned_on(
    load: Load, with_history: Path
) -> None:
    """The number of items and the size of one."""

    def settings(config: Path) -> tuple[bool, int, int]:
        """Read them back."""
        history = load(config, "browser").keymap.clipboard_history
        return history.persist, history.max_items, history.max_data_size

    assert settings(locations.shared_config()) == (False, 0, 10485760)
    assert settings(with_history)[1:] == settings(UPSTREAM)[1:] == (500, 10485760)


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
