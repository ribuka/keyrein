"""Starts keyrein for keyrein.exe, which has no console to say why it did not start."""

import ctypes
import logging
from ctypes import wintypes

from keyhac.core import log
from keyhac.main import main

#: The exit code of a wrong command line or a missing configuration.
_CANNOT_START = 2

_MB_ICONERROR = 0x10

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.MessageBoxW.argtypes = (
    wintypes.HWND,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.UINT,
)
user32.MessageBoxW.restype = ctypes.c_int


def run() -> int:
    """Run keyrein with the arguments in ``sys.argv``.

    Shows a message box when it ends with exit code 2. The other failures have
    their own: ``main()`` tells of a keyrein already running, and the launcher
    (``windows_app/src/launcher.c``) of an exception.

    Returns:
        The exit code for the process.
    """
    code = _run_main()
    if code == _CANNOT_START:
        user32.MessageBoxW(None, _reason(), "keyrein failed to start", _MB_ICONERROR)
    return code


def _run_main() -> int:
    """Call ``main()``, which argparse leaves with SystemExit.

    Returns:
        The exit code, returned or raised.
    """
    try:
        return main()
    except SystemExit as error:
        if error.code is None:
            return 0
        return error.code if isinstance(error.code, int) else 1


def _reason() -> str:
    """Say why keyrein did not start.

    Returns:
        The errors logged so far. A wrong argument logs none: argparse writes to
        stderr, which the exe does not have.
    """
    # Plain text, such as the version banner, has a level above every log level.
    errors = [
        line
        for line, level in log.Console.get_instance().lines()
        if logging.ERROR <= level <= logging.CRITICAL
    ]
    return "\n".join(errors) or "Check the command-line options."
