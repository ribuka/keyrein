"""What keyrein.exe tells the user when it does not start."""

import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from keyhac.core import log
from keyrein import launch

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def boxes(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Record the message boxes instead of showing them.

    Returns:
        The title and the text of each box so far.
    """
    shown: list[tuple[str, str]] = []

    class FakeUser32:
        """The part of user32.dll that shows the box."""

        def MessageBoxW(self, owner: None, text: str, title: str, flags: int) -> int:
            """Note the box and press OK."""
            shown.append((title, text))
            return 1

    monkeypatch.setattr(launch, "user32", FakeUser32())
    monkeypatch.setattr(log.Console, "_instance", None)
    return shown


@pytest.fixture
def start(monkeypatch: pytest.MonkeyPatch) -> Callable[..., int]:
    """Provide a function that starts keyrein as the exe does.

    Returns:
        Takes the arguments and returns the exit code.
    """
    monkeypatch.setattr("keyhac.tls.use_os_trust_store", lambda: None)

    def run(*arguments: str) -> int:
        """Start keyrein with these arguments and no stderr, like the exe."""
        monkeypatch.setattr(sys, "argv", ["keyrein", *arguments])
        monkeypatch.setattr(sys, "stderr", None)
        monkeypatch.setattr(sys, "stdout", None)
        return launch.run()

    return run


def test_a_missing_configuration_is_told_in_a_box(
    start: Callable[..., int],
    boxes: list[tuple[str, str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The box shows the logged error, without the version logged before it."""
    monkeypatch.setattr("keyrein.locations.CONFIG_DIR", tmp_path)
    assert start("--no-ui") == 2
    [(title, text)] = boxes
    assert title == "keyrein failed to start"
    missing = tmp_path / "keymap.yml"
    assert text.endswith(f"keyrein needs its shared configuration: {missing} not found")
    assert "\n" not in text


def test_a_python_configuration_is_refused_in_a_box(
    start: Callable[..., int], boxes: list[tuple[str, str]], tmp_path: Path
) -> None:
    """It is refused by its name, before anything in it could run."""
    given = tmp_path / "config.py"
    given.write_text("raise SystemExit(99)", encoding="utf-8")
    assert start("--no-ui", "--config", str(given)) == 2
    [(_title, text)] = boxes
    assert text.endswith(f"keyrein reads its key assignments from a .yml file: {given}")


def test_a_wrong_argument_is_told_in_a_box(
    start: Callable[..., int], boxes: list[tuple[str, str]]
) -> None:
    """Nothing is logged for it, so the box points to the options."""
    assert start("--no-such-option") == 2
    assert boxes == [("keyrein failed to start", "Check the command-line options.")]


@pytest.mark.parametrize("code", [0, 1])
def test_another_exit_code_is_passed_on_without_a_box(
    boxes: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    """Exit code 1 has a message of its own, also when an error was logged."""
    log.Console.get_instance().write("ERROR already running", 40)
    monkeypatch.setattr(launch, "main", lambda: code)
    assert launch.run() == code
    assert boxes == []


@pytest.mark.parametrize(
    ("raised", "code"), [(None, 0), (0, 0), (1, 1), (3, 3), ("a message", 1)]
)
def test_an_exit_from_inside_main_keeps_its_code(
    boxes: list[tuple[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    raised: int | str | None,
    code: int,
) -> None:
    """``--help`` ends this way, and so can a configuration."""

    def leave() -> int:
        """End as ``sys.exit()`` does."""
        raise SystemExit(raised)

    monkeypatch.setattr(launch, "main", leave)
    assert launch.run() == code
    assert boxes == []


def test_an_exception_is_left_to_the_launcher(
    boxes: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """launcher.c shows the traceback, so there must not be two boxes."""

    def fail() -> int:
        """Fail to start."""
        raise RuntimeError("broken")

    monkeypatch.setattr(launch, "main", fail)
    with pytest.raises(RuntimeError, match="broken"):
        launch.run()
    assert boxes == []


def test_the_launcher_does_not_write_to_keyhacs_folder() -> None:
    """The record of a failed start goes to keyrein's own state folder."""
    source = (ROOT / "windows_app" / "src" / "launcher.c").read_text(encoding="utf-8")
    assert ".keyhac" not in source
    assert "keyrein-error.log" in source
