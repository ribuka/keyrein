"""The features of Keyhac that keyrein does not offer."""

from pathlib import Path

import pytest
from puikit import Menu
from puikit.backends.memory_backend import MemoryBackend

from keyhac.core.keymap import Keymap
from keyhac.platform.fake import FakeFocusProvider, FakeInputHook
from keyhac.ui import console as console_module
from keyhac.ui import tray as tray_module
from keyhac.ui.console import ConsoleWindow


def _shown_texts(menu: Menu) -> list[str]:
    """List the labels of a menu, those of its submenus included.

    Args:
        menu: The menu to read.

    Returns:
        The labels.
    """
    labels = []
    for item in menu.items:
        labels.append(getattr(item, "label", ""))
        submenu = getattr(item, "submenu", None)
        if submenu is not None:
            labels += _shown_texts(submenu)
    return labels


def _offers_ai_integration(config: Path, monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """Open the console and the tray in memory, and look for the switch.

    Args:
        config: Where to write the configuration.
        monkeypatch: Puts the memory backend in place of the real one.

    Returns:
        The places that show it.
    """
    backend = MemoryBackend(width=100, height=30)
    monkeypatch.setattr(console_module, "create_backend", lambda _kind, **_o: backend)
    config.write_text("def configure(keymap):\n    pass\n", encoding="utf-8")
    hook = FakeInputHook()
    keymap = Keymap(hook, FakeFocusProvider(), "windows", config_path=str(config))
    console = ConsoleWindow(keymap, hook)
    console.open()
    console.panel.render()
    tray_module.install_tray(console, keymap, hook)
    places = set()
    if "AI Integration" in "\n".join(backend.snapshot()):
        places.add("console")
    if "AI Integration" in _shown_texts(backend.tray_calls[-1][1]):
        places.add("tray")
    return places


def test_the_ai_integration_has_no_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without one, no server starts and no token is written."""
    assert _offers_ai_integration(tmp_path / "config.py", monkeypatch) == set()


def test_a_configuration_cannot_start_the_ai_server(tmp_path: Path) -> None:
    """Keyhac's old public name for it is still there, and would write a token."""
    config = tmp_path / "config.py"
    config.write_text(
        "def configure(keymap):\n    keymap.start_mcp_server()\n", encoding="utf-8"
    )
    keymap = Keymap(
        FakeInputHook(), FakeFocusProvider(), "windows", config_path=str(config)
    )
    assert keymap.configure()
    assert not keymap._mcp_server_running
    assert not (tmp_path / "mcp.json").exists()


def test_one_constant_brings_the_switch_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """This also shows that the test above looks in the right places."""
    monkeypatch.setattr(console_module, "AI_INTEGRATION", True)
    monkeypatch.setattr(tray_module, "AI_INTEGRATION", True)
    shown = _offers_ai_integration(tmp_path / "config.py", monkeypatch)
    assert shown == {"console", "tray"}
