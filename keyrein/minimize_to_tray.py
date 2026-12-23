"""Hiding a window to the tray when it is asked to minimize.

A tool window has no taskbar button, so Windows minimizes it to a small title
bar in the bottom left corner of the desktop instead.
"""

import ctypes
from collections.abc import Callable
from ctypes import wintypes

from puikit.backend import Backend

from keyhac.core import log

logger = log.getLogger("MinimizeToTray")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_HOOKPROC = ctypes.WINFUNCTYPE(wintypes.LPARAM, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32.SetWindowsHookExW.argtypes = (ctypes.c_int, _HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.CallNextHookEx.restype = wintypes.LPARAM
user32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = ()
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

_WH_CBT = 5
_HCBT_MINMAX = 1
#: SW_SHOWMINIMIZED, SW_MINIMIZE, SW_SHOWMINNOACTIVE, SW_FORCEMINIMIZE
_MINIMIZING = frozenset({2, 6, 7, 11})


class MinimizeToTray:
    """Hides one window whenever anything tries to minimize it.

    The hook sees a minimize before it happens, whether it comes from the
    title bar's menu or from ``ShowWindow`` in any process. Create this on the
    thread that owns the window, and keep it referenced while the window lives.
    """

    def __init__(self, hwnd: int, hide: Callable[[], None]) -> None:
        """Start watching the window.

        Args:
            hwnd: The window to watch.
            hide: Hides the window; called in place of the minimize.
        """
        self._hwnd = hwnd
        self._hide = hide
        self._proc = _HOOKPROC(self._on_cbt)  # Windows holds no reference to it
        self._hook = user32.SetWindowsHookExW(_WH_CBT, self._proc, None, kernel32.GetCurrentThreadId())
        if not self._hook:
            logger.warning(
                f"SetWindowsHookExW failed with error {ctypes.get_last_error()}; "
                "minimizing leaves the window on the desktop."
            )

    def remove(self) -> None:
        """Stop watching; the window minimizes as usual again."""
        if self._hook:
            user32.UnhookWindowsHookEx(self._hook)
            self._hook = None

    def _on_cbt(self, code: int, wparam: int, lparam: int) -> int:
        """Replace a minimize of the window with hiding it.

        Returns:
            1 to stop the minimize, otherwise what the next hook answers.
        """
        if code == _HCBT_MINMAX and wparam == self._hwnd and lparam & 0xFFFF in _MINIMIZING:
            self._hide()
            return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)


def minimize_to_tray(backend: Backend) -> MinimizeToTray | None:
    """Hide a backend's main window whenever anything tries to minimize it.

    Args:
        backend: An open backend.

    Returns:
        What to keep referenced while the window lives, or None when the
        backend has no window of Windows.
    """
    # PuiKit has no public name for it. An app that cannot find it still starts.
    hwnd = getattr(backend, "_hwnd", None)
    if not hwnd:
        logger.warning("No window handle; minimizing leaves the window on the desktop.")
        return None
    return MinimizeToTray(hwnd, backend.main_window.hide)
