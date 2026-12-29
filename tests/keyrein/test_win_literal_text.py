"""Text with a hyphen past Microsoft IME, live: into a window of this process.

It starts at the action of a key: no keyboard hook is installed.
"""

import ctypes
import datetime
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("Windows-only platform layer", allow_module_level=True)

# Takes focus and sends real input: a VM's, not your desktop (conftest).
pytestmark = pytest.mark.desktop

from keyhac.core.keymap import Keymap
from keyhac.platform.fake import FakeFocusProvider
from keyhac.platform.win.hook import WinInputHook
from keyhac.platform.win.ime import WinImeProvider
from keyhac.platform.win.window import WinWindow
from keyrein import key_presses, key_sequence
from keyrein.key_sequence import Send
from keyrein.keymap_actions import Date, Step, Text
from tests.test_win_ime import (
    ImeProbe,
    _layouts_with_and_without_ime,
    user32,
)

DATE = "2026-12-29"
_WS_CHILD_VISIBLE_MULTILINE = 0x50000004


class _RichEditProbe(ImeProbe):
    """A window with a RichEdit control, which the IME treats unlike a plain one."""

    def __init__(self) -> None:
        """Open it, with the control in place of the plain one."""
        super().__init__()
        ctypes.WinDLL("msftedit")
        user32.DestroyWindow(self.edit)
        self.edit = user32.CreateWindowExW(
            0,
            "RICHEDIT50W",
            "",
            _WS_CHILD_VISIBLE_MULTILINE,
            *(0, 0, 300, 100),
            self.hwnd,
            *(1, None, None),
        )
        assert self.edit


@pytest.fixture(params=[ImeProbe, _RichEditProbe])
def probe(request: pytest.FixtureRequest) -> Iterator[ImeProbe]:
    """Provide a window with the focus, and a Japanese IME that is on.

    Yields:
        The window.
    """
    with_ime, _without = _layouts_with_and_without_ime()
    if not with_ime:
        pytest.skip("no IME layout installed (Microsoft IME needed)")
    window = request.param()
    layout = user32.GetKeyboardLayout(0)
    ime = WinImeProvider()
    try:
        WinWindow(window.hwnd).activate()
        user32.SetFocus(window.edit)
        user32.ActivateKeyboardLayout(with_ime[0], 0)
        window.pump(0.3)
        window.require_focus()
        assert ime.set_status(True)
        window.pump(0.3)
        yield window
    finally:
        # An IME that was just closed costs the next test's input its tail.
        ime.set_status(False)
        window.pump(0.3)
        user32.ActivateKeyboardLayout(layout, 0)
        window.destroy()


@pytest.fixture(params=[Date("%Y-%m-%d"), Text(DATE)], ids=["date", "text"])
def step(request: pytest.FixtureRequest) -> Step:
    """Provide what the key types: a date and a text that come out the same.

    Returns:
        It, as read from a file.
    """
    return request.param


@pytest.fixture
def send(step: Step, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Send:
    """Provide the action of a key that types the date.

    Returns:
        The action.
    """
    monkeypatch.setattr(key_presses, "time", time)
    now = datetime.datetime(2026, 12, 29)
    monkeypatch.setattr(key_sequence, "_now", lambda: now)
    config = tmp_path / "keymap.yml"
    config.write_text("keys: {}", encoding="utf-8")
    keymap = Keymap(
        WinInputHook(),
        FakeFocusProvider(),
        "windows",
        config_path=str(config),
    )
    assert keymap.configure()
    keymap.ime_provider = WinImeProvider()
    return Send(keymap, (step,), 0, 30, repeats=True)


def _read(probe: ImeProbe, length: int) -> str:
    """Wait for the text, and read what there is when it does not come."""
    limit = time.monotonic() + 3
    while len(probe.read()) < length and time.monotonic() < limit:
        probe.pump(0.05)
    # The keys after the text, and what the IME does with it.
    probe.pump(0.3)
    probe.require_focus()
    return probe.read()


def test_the_hyphens_stay_and_the_ime_is_left_on(probe: ImeProbe, send: Send) -> None:
    """The IME makes a long vowel mark of a hyphen that it gets."""
    send.start(is_repeat=False)
    assert _read(probe, len(DATE)) == DATE
    assert WinImeProvider().get_status() is True


def test_the_hyphens_stay_while_the_key_is_held(probe: ImeProbe, send: Send) -> None:
    """The window can be in the middle of the text before when the next one is sent."""
    for number in range(5):
        probe.require_focus()
        send.start(is_repeat=number > 0)
        probe.pump(0.033)
    assert _read(probe, 5 * len(DATE)) == DATE * 5
    assert WinImeProvider().get_status() is True
