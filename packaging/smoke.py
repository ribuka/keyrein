"""Check that the zip for distribution holds what it should and that keyrein starts from it.

    uv run packaging/smoke.py <zip>

Unpacks the zip into a temporary folder and starts keyrein.exe several times,
which hooks the keyboard and shows windows. Quit a running keyrein first: a
second one does not start. Exits with 1 at the first check that fails.
"""

import argparse
import contextlib
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable, Generator
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CONSOLE_TITLE = "keyrein"
FAILURE_TITLE = "keyrein failed to start"

_TIMEOUT_SECONDS = 60
_WM_CLOSE = 0x0010

user32 = ctypes.WinDLL("user32", use_last_error=True)
_EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = (_EnumWindowsProc, wintypes.LPARAM)
user32.EnumWindows.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = (
    wintypes.HWND,
    ctypes.POINTER(wintypes.DWORD),
)
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
user32.GetWindowTextW.restype = ctypes.c_int
user32.IsWindowVisible.argtypes = (wintypes.HWND,)
user32.IsWindowVisible.restype = wintypes.BOOL
user32.PostMessageW.argtypes = (
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
)
user32.PostMessageW.restype = wintypes.BOOL


class CheckError(Exception):
    """The zip is not as it should be."""


def _expect(what: str, actual: object, expected: object) -> None:
    """Fail unless two values are the same.

    Args:
        what: What the values are, for the message.
        actual: What was found.
        expected: What the specification says.

    Raises:
        CheckError: When they differ.
    """
    if actual != expected:
        raise CheckError(f"{what}: {actual!r}, expected {expected!r}")


def _names(folder: Path) -> set[str]:
    """List a folder.

    Args:
        folder: The folder.

    Returns:
        The names of the files and folders in it.
    """
    return {path.name for path in folder.iterdir()}


def _windows(pid: int) -> dict[str, int]:
    """Find the windows a process shows.

    Args:
        pid: The process.

    Returns:
        The handle of each visible window, by title.
    """
    found: dict[str, int] = {}

    def note(hwnd: int, _: int) -> bool:
        """Keep the window if it is the process's, and go on to the next."""
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, title, len(title))
            found[title.value] = hwnd
        return True

    user32.EnumWindows(_EnumWindowsProc(note), 0)
    return found


def _wait_for_window(process: subprocess.Popen[bytes], title: str) -> int:
    """Wait until the process shows a window.

    Args:
        process: The process.
        title: The whole title of the window.

    Returns:
        The handle of the window.

    Raises:
        CheckError: When the process ends first, or shows no such window in time.
    """
    deadline = time.monotonic() + _TIMEOUT_SECONDS
    windows: dict[str, int] = {}
    while time.monotonic() < deadline:
        windows = _windows(process.pid)
        if title in windows:
            return windows[title]
        if process.poll() is not None:
            raise CheckError(
                f"exited with {process.returncode} before showing {title!r}"
            )
        time.sleep(0.2)
    raise CheckError(
        f"no window {title!r} in {_TIMEOUT_SECONDS} seconds, only {list(windows)}"
    )


@contextlib.contextmanager
def _started(folder: Path, *arguments: str) -> Generator[subprocess.Popen[bytes]]:
    """Run keyrein.exe, and stop it at the end.

    Args:
        folder: The unpacked folder.
        *arguments: The command-line arguments.

    Yields:
        The process.
    """
    # Not the user's own data, and not the folder of the exe as the current one.
    environ = os.environ | {"LOCALAPPDATA": str(folder.parent / "local")}
    process = subprocess.Popen(
        [folder / "keyrein.exe", *arguments], cwd=folder.parent, env=environ
    )
    try:
        yield process
    finally:
        process.kill()
        process.wait()


#: Prints which configuration keyrein reads, and the keys assigned in it.
#: runtime\\python.exe does not look for modules where keyrein.exe does.
_READ_CONFIG = """
import sys
from pathlib import Path
root = Path(sys.executable).parents[1]
sys.path += [str(root / "Lib" / "site-packages"), str(root / "app")]
from keyhac.core import paths
from desktop_io.vk import init_key_names
from keyrein.keymap_file import read_keymap_file
init_key_names("windows", "jis")
chosen = Path(paths.resolve().config_path)
print(chosen.name, *(item.key for item in read_keymap_file(chosen).assignments))
"""


def check_contents(folder: Path) -> None:
    """Check what is in the zip and what Windows shows about keyrein.exe.

    Args:
        folder: The unpacked folder, before anything ran in it.
    """
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    dist_info = f"keyrein-{version}.dist-info"
    _expect("beside keyrein", _names(folder.parent), {"keyrein"})
    _expect(
        "keyrein",
        _names(folder),
        {
            "keyrein.exe",
            "LICENSE",
            "THIRD_PARTY_NOTICES.txt",
            "config",
            "app",
            "runtime",
            "Lib",
            "keyhac-mcp-bridge.exe",
            "keyhac-mcp-bridge.cmd",
        },
    )
    _expect("config", _names(folder / "config"), {"keymap.yml"})
    _expect(
        "app",
        _names(folder / "app"),
        {"keyhac", "desktop_io", "puikit", "keyrein", dist_info},
    )
    private = {"direct_url.json", "uv_build.json", "uv_cache.json"}
    _expect(
        "files about the build PC in dist-info",
        _names(folder / "app" / dist_info) & private,
        set(),
    )
    expected = {
        "FileDescription": "keyrein",
        "InternalName": "keyrein",
        "ProductName": "keyrein",
        "OriginalFilename": "keyrein.exe",
        "CompanyName": "keyrein contributors",
        "LegalCopyright": "Copyright (c) craftware, keyrein contributors",
        "FileVersion": version,
        "ProductVersion": version,
    }
    info = _file_info(folder / "keyrein.exe")
    _expect("file information", {name: info[name] for name in expected}, expected)


def check_python(folder: Path) -> None:
    """Check the Python that **Sync Python Packages** runs pip on.

    keyrein.exe loads the DLL beside it, so keyrein starts without this one.

    Args:
        folder: The unpacked folder.
    """
    code = (
        "import platform, sysconfig;"
        "print(platform.python_version(), platform.machine(),"
        " 'free-threaded', sysconfig.get_config_var('Py_GIL_DISABLED'))"
    )
    bundled, ours = (
        subprocess.run(
            [python, "-c", code], capture_output=True, text=True, check=False
        )
        for python in (folder / "runtime" / "python.exe", sys.executable)
    )
    _expect("errors of runtime\\python.exe", bundled.stderr, "")
    codes = (bundled.returncode, ours.returncode)
    _expect("exit codes of runtime\\python.exe and this Python", codes, (0, 0))
    _expect("runtime\\python.exe", bundled.stdout, ours.stdout)


def _file_info(path: Path) -> dict[str, object]:
    """Read the version information of an exe.

    Args:
        path: The exe.

    Returns:
        Each property of the VersionInfo object of PowerShell, by name.
    """
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "(Get-Item -LiteralPath $env:KEYREIN_EXE).VersionInfo | ConvertTo-Json",
        ],
        env=os.environ | {"KEYREIN_EXE": str(path)},
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def check_start(folder: Path) -> None:
    """Check that keyrein starts as it was unpacked.

    Args:
        folder: The unpacked folder.
    """
    with _started(folder) as process:
        _wait_for_window(process, CONSOLE_TITLE)


def check_local_config(folder: Path) -> None:
    """Check that the user's own configuration beside the exe is read.

    The bundled Python reads it with the bundled code: keyrein.exe shows nothing
    outside its console that tells which one it read.

    Args:
        folder: The unpacked folder.
    """
    local = folder / "config" / "keymap.local.yml"
    local.write_text("keys: {F13: F14}\n", encoding="utf-8")
    python = folder / "runtime" / "python.exe"
    try:
        result = subprocess.run(
            [python, "-c", _READ_CONFIG],
            capture_output=True,
            text=True,
            check=False,
        )
    finally:
        local.unlink()
    _expect("errors of reading the configuration", result.stderr, "")
    _expect("configuration read", result.stdout, "keymap.local.yml F13\n")


def check_config_argument(folder: Path) -> None:
    """Check that ``--config`` reaches keyrein whole.

    A file that does not exist is created as a copy of the default one.

    Args:
        folder: The unpacked folder.
    """
    given = folder.parent / "my configs" / "試す keymap.yml"
    with _started(folder, "--config", str(given)) as process:
        # The configuration is read before the window opens.
        _wait_for_window(process, CONSOLE_TITLE)
    created = given.read_bytes() if given.exists() else None
    default = (folder / "config" / "keymap.yml").read_bytes()
    _expect("configuration created", created, default)


def check_missing_config(folder: Path) -> None:
    """Check that a start without the default configuration says so.

    Args:
        folder: The unpacked folder. Its default configuration is deleted.
    """
    (folder / "config" / "keymap.yml").unlink()
    with _started(folder) as process:
        hwnd = _wait_for_window(process, FAILURE_TITLE)
        user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
        _expect("exit code", process.wait(_TIMEOUT_SECONDS), 2)


#: In this order: the contents before anything ran, the deletion last.
CHECKS: dict[str, Callable[[Path], None]] = {
    "contents": check_contents,
    "runtime\\python.exe": check_python,
    "start": check_start,
    "keymap.local.yml": check_local_config,
    "--config": check_config_argument,
    "missing keymap.yml": check_missing_config,
}


def main() -> int:
    """Run every check on the zip named on the command line.

    Returns:
        The exit code: 0 when all of them passed.
    """
    parser = argparse.ArgumentParser(description="Check the zip for distribution.")
    parser.add_argument("zip", type=Path)
    archive: Path = parser.parse_args().zip

    # Windows can hold the DLLs for a moment after the process ended.
    with tempfile.TemporaryDirectory(
        prefix="keyrein 確認 ", ignore_cleanup_errors=True
    ) as temporary:
        unpacked = Path(temporary).resolve() / "展開 先"
        with zipfile.ZipFile(archive) as file:
            file.extractall(unpacked)
        for name, check in CHECKS.items():
            try:
                check(unpacked / "keyrein")
            except CheckError as error:
                print(f"{name}: {error}", file=sys.stderr)
                return 1
            print(f"{name}: ok", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
