"""Keeps the Remote Desktop window of a PC in a state that lets input through.

While it is minimized, neither keys nor the mouse reach the session at the other end
(docs/spec/rdp.md).
"""

import contextlib
import ctypes
import time
from collections.abc import Generator
from ctypes import wintypes

import keyhac  # noqa: F401 - has to be loaded before desktop_io, whose log it names
from desktop_io.platform.win.window import WinWindow, WinWindowProvider

_CLIENT = "mstsc"
_SW_SHOWNOACTIVATE = 4
_SW_SHOWMINNOACTIVE = 7
_SETTLE_SECONDS = 3

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.ShowWindowAsync.argtypes = (wintypes.HWND, ctypes.c_int)
_user32.ShowWindowAsync.restype = wintypes.BOOL


def _find(host: str) -> WinWindow | None:
    """Look for the Remote Desktop window of a PC.

    Args:
        host: The computer name its title starts with.

    Returns:
        The window; None when this PC has none.
    """
    for window in WinWindowProvider().list_windows():
        title = window.title or ""
        if title.lower().startswith(host.lower()) and window.app_name == _CLIENT:
            return window
    return None


def _show(window: WinWindow) -> None:
    """Show a minimized window without taking the focus.

    Args:
        window: The window.
    """
    _user32.ShowWindowAsync(window.hwnd, _SW_SHOWNOACTIVATE)
    # Nothing here can see when the other end takes input again; session.ps1 checks it.
    time.sleep(_SETTLE_SECONDS)


@contextlib.contextmanager
def shown(host: str) -> Generator[None]:
    """Show the window if it is minimized, and minimize it again afterwards.

    Does nothing when this PC is not the one connected.

    Args:
        host: The computer name of the PC at the other end.
    """
    window = _find(host)
    if window is None or not window.is_minimized():
        yield
        return
    _show(window)
    try:
        yield
    finally:
        _user32.ShowWindowAsync(window.hwnd, _SW_SHOWMINNOACTIVE)


def refresh(host: str) -> bool:
    """Minimize the window and show it again, which lets input through once more.

    The other end can stop taking input although the window is not minimized, as after
    the connection to this PC itself was cut (docs/spec/rdp.md).

    Args:
        host: The computer name of the PC at the other end.

    Returns:
        False when this PC has no such window.
    """
    window = _find(host)
    if window is None:
        return False
    _user32.ShowWindowAsync(window.hwnd, _SW_SHOWMINNOACTIVE)
    time.sleep(_SETTLE_SECONDS)
    _show(window)
    return True
