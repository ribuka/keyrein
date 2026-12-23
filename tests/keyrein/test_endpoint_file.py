"""The file with the MCP server's port and token."""

import io
import json
import subprocess
from pathlib import Path

import pytest

from keyhac.core.keymap import Keymap
from keyhac.mcp import bridge
from keyhac.mcp.server import MCPServer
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


def test_a_shorter_endpoint_leaves_nothing_of_the_earlier_one(tmp_path: Path) -> None:
    """The file is written over, not replaced."""
    path = tmp_path / "mcp.json"
    endpoint_file.publish(str(path), {"token": "everyday", "bridge": "x" * 200})
    endpoint_file.publish(str(path), {"token": "dev"})
    assert json.loads(path.read_text(encoding="utf-8")) == {"token": "dev"}


def test_a_file_the_bridge_is_reading_can_be_written(tmp_path: Path) -> None:
    """The bridge opens it on every request, in the way ``open()`` does."""
    path = tmp_path / "mcp.json"
    endpoint_file.publish(str(path), {"token": "everyday"})
    with path.open(encoding="utf-8"):
        endpoint_file.publish(str(path), {"token": "dev"})
    assert json.loads(path.read_text(encoding="utf-8")) == {"token": "dev"}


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
    in_the_way = tmp_path / "mcp.json"
    in_the_way.mkdir()
    with pytest.raises(PermissionError):
        keymap._start_mcp_server(timeout=None)
    assert not keymap._mcp_server_running
    keymap._stop_mcp_server()
    in_the_way.rmdir()
    keymap._start_mcp_server(timeout=None)
    assert keymap._mcp_server_running
    keymap._stop_mcp_server()


def test_a_stopping_server_leaves_the_file_of_a_later_one(tmp_path: Path) -> None:
    """The later one still runs, and its clients read the file on every request."""
    path = tmp_path / "mcp.json"
    everyday = MCPServer(ToolRegistry(None), str(path))
    dev = MCPServer(ToolRegistry(None), str(path))
    everyday.start()
    dev.start()
    everyday.stop()
    assert json.loads(path.read_text(encoding="utf-8"))["token"] == dev.token
    dev.stop()


def test_the_bridge_takes_the_file_of_a_stopped_server_for_a_server_that_is_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The file stays, so its port must read as a switch that is off."""
    server = MCPServer(ToolRegistry(None), str(tmp_path / "mcp.json"))
    server.start()
    server.stop()
    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {}}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(request) + "\n"))
    bridge.main(["--config", str(tmp_path / "keymap.py")])
    answer = json.loads(capsys.readouterr().out)["result"]
    assert answer["isError"]
    assert "MCP Server" in answer["content"][0]["text"]


def test_an_agent_can_ask_which_configuration_is_running(
    keymap: Keymap, tmp_path: Path
) -> None:
    """Up to three are side by side; editing another one changes nothing here."""
    config = tmp_path / "keymap.dev.py"
    assert f"\nconfig: {config}\n" in ToolRegistry(keymap).describe_keymap()
