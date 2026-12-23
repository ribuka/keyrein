"""The file with the MCP server's port and token."""

import json
import subprocess
from pathlib import Path
from typing import TextIO

import pytest

from keyhac.core.keymap import Keymap
from keyhac.mcp.tools import ToolRegistry
from keyhac.platform.fake import FakeFocusProvider, FakeInputHook
from keyrein import endpoint_file


@pytest.fixture
def shared_folder(tmp_path: Path) -> Path:
    """Make a folder every account of the PC can read, as one outside the profile is.

    Returns:
        The folder.
    """
    folder = tmp_path / "config"
    folder.mkdir()
    # S-1-5-32-545 is the Users group, whatever the language of Windows.
    grant = ["icacls", str(folder), "/grant", "*S-1-5-32-545:(OI)(CI)R"]
    subprocess.run(grant, check=True, capture_output=True)
    return folder


def _users_can_open(path: Path) -> bool:
    """Say whether the Users group appears in the file's access rights.

    Returns:
        True when it does.
    """
    saved = path.parent / "acl.txt"
    save = ["icacls", str(path), "/save", str(saved)]
    subprocess.run(save, check=True, capture_output=True)
    return ";;;BU)" in saved.read_text(encoding="utf-16-le")


def test_other_accounts_cannot_read_the_token(shared_folder: Path) -> None:
    """A token lets its reader press keys as this user."""
    path = shared_folder / "mcp.json"
    endpoint_file.publish(str(path), {"token": "secret", "port": 1})
    assert not _users_can_open(path)
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "token": "secret",
        "port": 1,
    }


def test_a_readable_file_left_behind_does_not_pass_on_its_rights(
    shared_folder: Path,
) -> None:
    """A killed server leaves its file, and an older version made it readable."""
    path = shared_folder / "mcp.json"
    path.write_text("{}", encoding="utf-8")
    assert _users_can_open(path)
    endpoint_file.publish(str(path), {"token": "secret"})
    assert not _users_can_open(path)


def test_a_stopping_server_takes_its_own_file_away(tmp_path: Path) -> None:
    """The token of a server that is gone is of no use to a client."""
    path = tmp_path / "mcp.json"
    endpoint_file.publish(str(path), {"token": "everyday"})
    endpoint_file.withdraw(str(path), "everyday")
    assert not path.exists()


def test_a_stopping_server_leaves_the_file_of_a_later_one(tmp_path: Path) -> None:
    """The later one still runs, and its clients read the file on every request."""
    path = tmp_path / "mcp.json"
    endpoint_file.publish(str(path), {"token": "everyday"})
    endpoint_file.publish(str(path), {"token": "dev"})
    endpoint_file.withdraw(str(path), "everyday")
    assert json.loads(path.read_text(encoding="utf-8")) == {"token": "dev"}


@pytest.mark.parametrize("content", [None, "", "[]", "{}", '{"token": 1}'])
def test_stopping_goes_on_whatever_is_in_the_file(
    tmp_path: Path, content: str | None
) -> None:
    """The user or another program may have changed or deleted it."""
    path = tmp_path / "mcp.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    endpoint_file.withdraw(str(path), "everyday")
    assert path.exists() == (content is not None)


def test_a_file_the_bridge_is_reading_is_replaced_once_it_is_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bridge opens it on every request, and Windows refuses meanwhile."""
    path = tmp_path / "mcp.json"
    endpoint_file.publish(str(path), {"token": "everyday"})
    bridge = path.open(encoding="utf-8")
    monkeypatch.setattr(endpoint_file.time, "sleep", lambda _seconds: bridge.close())
    endpoint_file.publish(str(path), {"token": "dev"})
    assert json.loads(path.read_text(encoding="utf-8")) == {"token": "dev"}


def test_a_stopping_server_waits_for_the_bridge_to_finish_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise the token of a server that is gone would stay behind."""
    path = tmp_path / "mcp.json"
    endpoint_file.publish(str(path), {"token": "everyday"})
    bridge = path.open(encoding="utf-8")
    monkeypatch.setattr(endpoint_file.time, "sleep", lambda _seconds: bridge.close())
    endpoint_file.withdraw(str(path), "everyday")
    assert not path.exists()


def test_nobody_publishes_between_the_look_and_the_deletion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stopping server would delete the file of the one that did."""
    path = tmp_path / "mcp.json"
    endpoint_file.publish(str(path), {"token": "everyday"})
    load = json.load

    def publish_after_the_look(file: TextIO) -> object:
        published = load(file)
        with pytest.raises(PermissionError):
            endpoint_file.publish(str(path), {"token": "dev"})
        return published

    monkeypatch.setattr(endpoint_file.json, "load", publish_after_the_look)
    endpoint_file.withdraw(str(path), "everyday")
    assert not path.exists()


@pytest.fixture
def keymap(tmp_path: Path) -> Keymap:
    """Load an empty dev configuration.

    Returns:
        The engine.
    """
    config = tmp_path / "keymap.dev.py"
    config.write_text("def configure(keymap):\n    pass\n", encoding="utf-8")
    keymap = Keymap(
        FakeInputHook(), FakeFocusProvider(), "windows", config_path=str(config)
    )
    assert keymap.configure()
    return keymap


def test_a_server_that_could_not_publish_can_be_started_again(
    keymap: Keymap, tmp_path: Path
) -> None:
    """The switch must show off, and turning it off must not wait forever."""
    path = tmp_path / "mcp.json"
    path.write_text("{}", encoding="utf-8")
    with path.open(encoding="utf-8"), pytest.raises(PermissionError):
        keymap._start_mcp_server(timeout=None)
    assert not keymap._mcp_server_running
    keymap._stop_mcp_server()
    keymap._start_mcp_server(timeout=None)
    assert keymap._mcp_server_running
    keymap._stop_mcp_server()
    assert not path.exists()


def test_an_agent_can_ask_which_configuration_is_running(
    keymap: Keymap, tmp_path: Path
) -> None:
    """Up to three are side by side; editing another one changes nothing here."""
    config = tmp_path / "keymap.dev.py"
    assert f"\nconfig: {config}\n" in ToolRegistry(keymap).describe_keymap()
