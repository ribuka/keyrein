"""Which configuration each keyrein runs, and where its state goes."""

import subprocess
import sys
from pathlib import Path

import pytest

from keyhac.core import paths
from keyhac.core.clipboard_history import ClipboardHistory
from keyhac.core.keymap import Keymap
from keyhac.core.settings import Settings
from keyhac.mcp.bridge import endpoint_path
from keyhac.platform.fake import FakeFocusProvider, FakeInputHook
from keyrein import locations
from keyrein.identity import DEV, EVERYDAY, Edition

ROOT = Path(__file__).resolve().parents[2]

#: Every edition with every set of files beside keymap.py, and the one it runs.
CHOICES = [
    (EVERYDAY, [], "keymap.py"),
    (EVERYDAY, ["keymap.local.py"], "keymap.local.py"),
    (EVERYDAY, ["keymap.dev.py"], "keymap.py"),
    (EVERYDAY, ["keymap.dev.py", "keymap.local.py"], "keymap.local.py"),
    (DEV, [], "keymap.py"),
    (DEV, ["keymap.local.py"], "keymap.local.py"),
    (DEV, ["keymap.dev.py"], "keymap.dev.py"),
    (DEV, ["keymap.dev.py", "keymap.local.py"], "keymap.dev.py"),
]


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Stand in for the checkout's ``config/``, so the developer's own is not read.

    Returns:
        The folder, holding only the shared configuration.
    """
    folder = tmp_path / "checkout" / "config"
    folder.mkdir(parents=True)
    (folder / "keymap.py").touch()
    monkeypatch.setattr(locations, "CONFIG_DIR", folder)
    return folder


@pytest.fixture
def local_app_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the home and ``%LOCALAPPDATA%`` at empty folders.

    Returns:
        The local app data folder.
    """
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    return tmp_path / "local"


@pytest.fixture
def exe_folder(
    tmp_path: Path, config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Pretend to run from the unpacked zip, started from another folder.

    Returns:
        The folder of keyrein.exe, holding only the shared configuration.
    """
    folder = tmp_path / "unpacked" / "keyrein"
    (folder / "app" / "keyhac").mkdir(parents=True)
    (folder / "config").mkdir()
    (folder / "config" / "keymap.py").touch()
    monkeypatch.setattr(sys, "executable", str(folder / "keyrein.exe"))
    monkeypatch.chdir(tmp_path)
    return folder


@pytest.mark.parametrize(("edition", "present", "chosen"), CHOICES)
def test_the_first_file_of_the_edition_is_chosen(
    config_dir: Path, edition: Edition, present: list[str], chosen: str
) -> None:
    """The everyday one never runs what is being tried out in keymap.dev.py."""
    for name in present:
        (config_dir / name).touch()
    assert Path(paths.resolve(edition=edition).config_path) == config_dir / chosen


@pytest.mark.parametrize("edition", [EVERYDAY, DEV])
def test_a_folder_without_the_shared_configuration_is_an_error(
    config_dir: Path, edition: Edition
) -> None:
    """The message names the missing file, also when another one is there."""
    (config_dir / "keymap.local.py").touch()
    (config_dir / "keymap.py").unlink()
    with pytest.raises(
        locations.MissingConfigError,
        match="^keyrein needs its shared configuration: .*keymap.py not found$",
    ):
        paths.resolve(edition=edition)


@pytest.mark.parametrize(("edition", "present", "chosen"), CHOICES)
def test_the_exe_chooses_in_the_same_order_from_the_folder_beside_it(
    exe_folder: Path,
    local_app_data: Path,
    edition: Edition,
    present: list[str],
    chosen: str,
) -> None:
    """The state still goes to the user's profile, not into the copied folder."""
    for name in present:
        (exe_folder / "config" / name).touch()
    resolved = paths.resolve(edition=edition)
    assert Path(resolved.config_path) == exe_folder / "config" / chosen
    for name in ("clipboard.json", "settings.json"):
        state = local_app_data / edition.state_dir_name / name
        assert Path(resolved.state_file(name)) == state


@pytest.mark.parametrize("edition", [EVERYDAY, DEV])
def test_the_exe_without_its_shared_configuration_does_not_use_another(
    exe_folder: Path, edition: Edition
) -> None:
    """The message names the file missing beside the exe."""
    missing = exe_folder / "config" / "keymap.py"
    missing.unlink()
    (exe_folder / "config" / "keymap.local.py").touch()
    with pytest.raises(locations.MissingConfigError) as error:
        paths.resolve(edition=edition)
    assert (
        str(error.value)
        == f"keyrein needs its shared configuration: {missing} not found"
    )


def test_config_py_beside_the_exe_comes_first_for_the_everyday_one_only(
    exe_folder: Path,
) -> None:
    """Portable mode, which needs no ``config/`` at all."""
    (exe_folder / "config.py").touch()
    (exe_folder / "config" / "keymap.local.py").touch()
    dev = paths.resolve(edition=DEV)
    assert Path(dev.config_path) == exe_folder / "config" / "keymap.local.py"
    (exe_folder / "config" / "keymap.py").unlink()
    everyday = paths.resolve(edition=EVERYDAY)
    assert Path(everyday.config_path) == exe_folder / "config.py"
    assert Path(everyday.state_file("clipboard.json")).parent == exe_folder


@pytest.mark.parametrize("edition", [EVERYDAY, DEV])
def test_a_config_given_to_the_exe_comes_before_all_others(
    exe_folder: Path, tmp_path: Path, edition: Edition
) -> None:
    """Also before portable mode, and with no shared configuration."""
    (exe_folder / "config.py").touch()
    (exe_folder / "config" / "keymap.py").unlink()
    resolved = paths.resolve(str(tmp_path / "mine.py"), edition)
    assert Path(resolved.config_path) == tmp_path / "mine.py"


def test_the_old_home_folder_is_not_read(
    config_dir: Path, local_app_data: Path, tmp_path: Path
) -> None:
    """``~/.keyrein`` was dropped; one left behind changes nothing."""
    old = tmp_path / "home" / ".keyrein"
    old.mkdir(parents=True)
    (old / "config.py").touch()
    assert Path(paths.resolve().config_path) == config_dir / "keymap.py"


@pytest.mark.parametrize(
    ("edition", "folder"), [(EVERYDAY, "keyrein"), (DEV, "keyrein-dev")]
)
def test_each_edition_keeps_its_state_apart_and_out_of_the_checkout(
    config_dir: Path, local_app_data: Path, edition: Edition, folder: str
) -> None:
    """The clipboard history holds what the user copied; git and agents work in the checkout."""
    resolved = paths.resolve(edition=edition)
    for name in ("clipboard.json", "settings.json"):
        assert Path(resolved.state_file(name)) == local_app_data / folder / name


def test_state_goes_to_the_same_place_without_the_environment_variable(
    config_dir: Path,
    local_app_data: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """%LOCALAPPDATA% can be missing in a stripped environment."""
    monkeypatch.delenv("LOCALAPPDATA")
    expected = tmp_path / "home" / "AppData" / "Local" / "keyrein" / "clipboard.json"
    assert Path(paths.resolve().state_file("clipboard.json")) == expected


def test_an_everyday_run_with_a_config_of_its_own_keeps_its_state_beside_it(
    local_app_data: Path, tmp_path: Path
) -> None:
    """A sandboxed run must not touch the everyday history."""
    resolved = paths.resolve(str(tmp_path / "mine.py"))
    assert Path(resolved.config_path) == tmp_path / "mine.py"
    assert Path(resolved.state_file("clipboard.json")) == tmp_path / "clipboard.json"


def test_a_dev_run_with_a_config_of_its_own_keeps_its_state_out_of_that_folder(
    local_app_data: Path, tmp_path: Path
) -> None:
    """The config may be one in the checkout."""
    resolved = paths.resolve(str(tmp_path / "mine.py"), DEV)
    assert Path(resolved.config_path) == tmp_path / "mine.py"
    assert (
        Path(resolved.state_file("clipboard.json"))
        == local_app_data / "keyrein-dev" / "clipboard.json"
    )


def test_state_without_a_path_is_the_everyday_one(local_app_data: Path) -> None:
    """The defaults of Keyhac's own classes must agree with what main() passes."""
    assert Path(Settings().filename) == local_app_data / "keyrein" / "settings.json"
    assert (
        Path(ClipboardHistory(provider=None).filename)
        == local_app_data / "keyrein" / "clipboard.json"
    )


def test_the_mcp_bridge_looks_beside_the_everyday_configuration(
    config_dir: Path,
) -> None:
    """That is where the running keyrein publishes its port."""
    assert Path(endpoint_path()) == config_dir / "mcp.json"


def test_only_the_shared_configuration_is_in_git() -> None:
    """What the user wrote and what keyrein writes beside it stay out."""
    names = [
        "keymap.py",
        "keymap.local.py",
        "keymap.dev.py",
        "mcp.json",
        "clipboard.json",
        "extensions/a.py",
    ]
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", *(f"config/{name}" for name in names)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.stdout.split() == [f"config/{name}" for name in names[1:]]


def test_the_shared_configuration_turns_muhenkan_into_an_arrow_layer(
    tmp_path: Path,
) -> None:
    """It loads, and only while Muhenkan is held are the letters arrows."""
    config = tmp_path / "keymap.py"
    config.write_bytes((ROOT / "config" / "keymap.py").read_bytes())
    hook = FakeInputHook("jis")
    keymap = Keymap(hook, FakeFocusProvider(), "windows", config_path=str(config))
    assert keymap.configure()
    hook.install(keymap._on_key_event, keymap._on_hook_restored)

    muhenkan, j, left = 29, ord("J"), 0x25
    assert hook.key(j, True) is False
    hook.key(j, False)
    hook.key(muhenkan, True)
    assert hook.key(j, True) is True
    assert (left, True, False) in hook.sent
