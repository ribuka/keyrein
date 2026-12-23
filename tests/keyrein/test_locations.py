"""Which configuration each keyrein runs, and where its state goes."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

from keyhac.core import paths
from keyhac.core.clipboard_history import ClipboardHistory
from keyhac.core.settings import Settings
from keyhac.mcp.bridge import endpoint_path
from keyrein import locations
from keyrein.identity import DEV, EVERYDAY, Edition

ROOT = Path(__file__).resolve().parents[2]

#: Every edition with every set of files beside keymap.yml, and the one it runs.
CHOICES = [
    (EVERYDAY, [], "keymap.yml"),
    (EVERYDAY, ["keymap.local.yml"], "keymap.local.yml"),
    (EVERYDAY, ["keymap.dev.yml"], "keymap.yml"),
    (EVERYDAY, ["keymap.dev.yml", "keymap.local.yml"], "keymap.local.yml"),
    (DEV, [], "keymap.yml"),
    (DEV, ["keymap.local.yml"], "keymap.local.yml"),
    (DEV, ["keymap.dev.yml"], "keymap.dev.yml"),
    (DEV, ["keymap.dev.yml", "keymap.local.yml"], "keymap.dev.yml"),
]


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Stand in for the checkout's ``config/``, so the developer's own is not read.

    Returns:
        The folder, holding only the shared configuration.
    """
    folder = tmp_path / "checkout" / "config"
    folder.mkdir(parents=True)
    (folder / "keymap.yml").touch()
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
    (folder / "config" / "keymap.yml").touch()
    monkeypatch.setattr(sys, "executable", str(folder / "keyrein.exe"))
    monkeypatch.chdir(tmp_path)
    return folder


@pytest.mark.parametrize(("edition", "present", "chosen"), CHOICES)
def test_the_first_file_of_the_edition_is_chosen(
    config_dir: Path, edition: Edition, present: list[str], chosen: str
) -> None:
    """The everyday one never runs what is being tried out in keymap.dev.yml."""
    for name in present:
        (config_dir / name).touch()
    assert Path(paths.resolve(edition=edition).config_path) == config_dir / chosen


@pytest.mark.parametrize("edition", [EVERYDAY, DEV])
def test_a_folder_without_the_shared_configuration_is_an_error(
    config_dir: Path, edition: Edition
) -> None:
    """The message names the missing file, also when another one is there."""
    (config_dir / "keymap.local.yml").touch()
    (config_dir / "keymap.yml").unlink()
    with pytest.raises(
        locations.MissingConfigError,
        match="^keyrein needs its shared configuration: .*keymap.yml not found$",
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
    missing = exe_folder / "config" / "keymap.yml"
    missing.unlink()
    (exe_folder / "config" / "keymap.local.yml").touch()
    with pytest.raises(locations.MissingConfigError) as error:
        paths.resolve(edition=edition)
    assert (
        str(error.value)
        == f"keyrein needs its shared configuration: {missing} not found"
    )


def test_a_keymap_beside_the_exe_comes_first_for_the_everyday_one_only(
    exe_folder: Path,
) -> None:
    """Portable mode, which needs no ``config/`` at all."""
    (exe_folder / "keymap.yml").touch()
    (exe_folder / "config" / "keymap.local.yml").touch()
    dev = paths.resolve(edition=DEV)
    assert Path(dev.config_path) == exe_folder / "config" / "keymap.local.yml"
    (exe_folder / "config" / "keymap.yml").unlink()
    everyday = paths.resolve(edition=EVERYDAY)
    assert Path(everyday.config_path) == exe_folder / "keymap.yml"
    assert Path(everyday.state_file("clipboard.json")).parent == exe_folder


@pytest.mark.parametrize("edition", [EVERYDAY, DEV])
def test_a_config_given_to_the_exe_comes_before_all_others(
    exe_folder: Path, tmp_path: Path, edition: Edition
) -> None:
    """Also before portable mode, and with no shared configuration."""
    (exe_folder / "keymap.yml").touch()
    (exe_folder / "config" / "keymap.yml").unlink()
    resolved = paths.resolve(str(tmp_path / "mine.yml"), edition)
    assert Path(resolved.config_path) == tmp_path / "mine.yml"


def test_the_old_home_folder_is_not_read(
    config_dir: Path, local_app_data: Path, tmp_path: Path
) -> None:
    """``~/.keyrein`` was dropped; one left behind changes nothing."""
    old = tmp_path / "home" / ".keyrein"
    old.mkdir(parents=True)
    (old / "config.py").touch()
    assert Path(paths.resolve().config_path) == config_dir / "keymap.yml"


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
    resolved = paths.resolve(str(tmp_path / "mine.yml"))
    assert Path(resolved.config_path) == tmp_path / "mine.yml"
    assert Path(resolved.state_file("clipboard.json")) == tmp_path / "clipboard.json"


def test_a_dev_run_with_a_config_of_its_own_keeps_its_state_out_of_that_folder(
    local_app_data: Path, tmp_path: Path
) -> None:
    """The config may be one in the checkout."""
    resolved = paths.resolve(str(tmp_path / "mine.yml"), DEV)
    assert Path(resolved.config_path) == tmp_path / "mine.yml"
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
        "keymap.yml",
        "keymap.local.yml",
        "keymap.dev.yml",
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


@pytest.mark.parametrize("edition", [EVERYDAY, DEV])
def test_a_python_configuration_left_behind_is_not_read(
    exe_folder: Path, edition: Edition
) -> None:
    """Not in ``config/`` and not beside the exe, where Keyhac's portable mode looks."""
    for name in ("keymap.py", "keymap.local.py", "keymap.dev.py"):
        (exe_folder / "config" / name).touch()
    (exe_folder / "config.py").touch()
    chosen = Path(paths.resolve(edition=edition).config_path)
    assert chosen == exe_folder / "config" / "keymap.yml"


@pytest.mark.parametrize(
    "document",
    ["README.md", "docs/installation.md", "docs/installation.ja.md", "docs/keymap.md"],
)
def test_no_document_leads_to_a_python_configuration(document: str) -> None:
    """One is not read, and nothing says so when it is there."""
    text = (ROOT / document).read_text(encoding="utf-8")
    assert re.findall(r"keymap(?:\.local|\.dev)?\.py", text) == []


def test_the_help_does_not_lead_to_a_python_configuration() -> None:
    """The same for ``keyrein --help``."""
    result = subprocess.run(
        [sys.executable, "-m", "keyhac", "--help"],
        check=True,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert "keymap.local.yml" in result.stdout
    assert ".py" not in result.stdout


@pytest.mark.parametrize("name", ["a.yml", "a.yaml", "A.YML", "my keys.local.yml"])
def test_a_yaml_file_can_be_given_as_the_configuration(name: str) -> None:
    """The case of the suffix does not matter on Windows."""
    locations.check_config_argument(name)


@pytest.mark.parametrize("name", ["config.py", "keymap", "a.yml.txt", ""])
def test_another_file_cannot_be_given_as_the_configuration(name: str) -> None:
    """The message repeats what was given."""
    with pytest.raises(
        locations.NotYamlError,
        match=f"^keyrein reads its key assignments from a .yml file: {re.escape(name)}$",
    ):
        locations.check_config_argument(name)
