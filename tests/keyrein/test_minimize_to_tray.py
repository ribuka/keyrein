"""Minimizing a tray app's window hides it instead of leaving it on the desktop."""

import ctypes
from collections.abc import Iterator
from ctypes import wintypes

import pytest
from puikit import WindowStyle
from puikit.backends import create_backend
from puikit.backends.memory_backend import MemoryBackend

from keyrein.minimize_to_tray import MinimizeToTray, minimize_to_tray

user32 = ctypes.WinDLL("user32")
user32.CreateWindowExW.argtypes = (
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    *(ctypes.c_int,) * 4,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    wintypes.LPVOID,
)
user32.CreateWindowExW.restype = wintypes.HWND
user32.DestroyWindow.argtypes = (wintypes.HWND,)
user32.DestroyWindow.restype = wintypes.BOOL
user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
user32.ShowWindow.restype = wintypes.BOOL
user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
user32.FindWindowW.restype = wintypes.HWND
user32.IsIconic.argtypes = (wintypes.HWND,)
user32.IsIconic.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = (wintypes.HWND,)
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = (wintypes.HWND, wintypes.LPRECT)
user32.GetWindowRect.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, *(ctypes.c_int,) * 4, wintypes.UINT)
user32.SetWindowPos.restype = wintypes.BOOL
user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.SendMessageW.restype = wintypes.LPARAM

WS_OVERLAPPEDWINDOW = 0x00CF0000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WM_SYSCOMMAND = 0x0112
SC_MINIMIZE = 0xF020
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
SW_MINIMIZE = 6
SW_SHOWMINNOACTIVE = 7
SW_SHOWNA = 8
SWP_NOSIZE_NOZORDER_NOACTIVATE = 0x0001 | 0x0004 | 0x0010
OFF_SCREEN = -30000


def _tool_window() -> int:
    """Open a tool window out of sight, without taking the focus.

    Returns:
        Its handle.
    """
    hwnd = user32.CreateWindowExW(
        WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
        "Static",
        "keyrein test",
        WS_OVERLAPPEDWINDOW,
        OFF_SCREEN,
        OFF_SCREEN,
        200,
        100,
        None,
        None,
        None,
        None,
    )
    assert hwnd
    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
    return hwnd


@pytest.fixture
def window() -> Iterator[int]:
    """Open a window that hides to the tray, and close it after the test.

    Yields:
        Its handle.
    """
    hwnd = _tool_window()
    watch = MinimizeToTray(hwnd, lambda: user32.ShowWindow(hwnd, SW_HIDE))
    yield hwnd
    watch.remove()
    user32.DestroyWindow(hwnd)


def test_minimize_in_the_title_bar_menu_hides_the_window(window: int) -> None:
    """The menu sends SC_MINIMIZE; the window must not stay on the desktop."""
    user32.SendMessageW(window, WM_SYSCOMMAND, SC_MINIMIZE, 0)
    assert not user32.IsWindowVisible(window)
    assert not user32.IsIconic(window)


def test_minimizing_from_code_hides_the_window(window: int) -> None:
    """A key bound to window.minimize() goes through ShowWindow, not the menu."""
    user32.ShowWindow(window, SW_MINIMIZE)  # the value window.minimize() passes
    assert not user32.IsWindowVisible(window)
    assert not user32.IsIconic(window)


def test_a_hidden_window_comes_back_at_its_own_size(window: int) -> None:
    """Showing it again must not bring back a minimized title bar."""
    before, after = wintypes.RECT(), wintypes.RECT()
    assert user32.GetWindowRect(window, ctypes.byref(before))
    user32.SendMessageW(window, WM_SYSCOMMAND, SC_MINIMIZE, 0)
    user32.ShowWindow(window, SW_SHOWNA)  # shows it as it is; does not restore
    assert user32.GetWindowRect(window, ctypes.byref(after))
    assert user32.IsWindowVisible(window)
    assert bytes(after) == bytes(before)


def test_other_windows_of_the_app_still_minimize(window: int) -> None:
    """Only the watched window hides."""
    other = _tool_window()
    try:
        # Unlike SW_MINIMIZE, this does not bring another window to the front.
        user32.ShowWindow(other, SW_SHOWMINNOACTIVE)
        assert user32.IsIconic(other)
        assert user32.IsWindowVisible(window)
    finally:
        user32.DestroyWindow(other)


def test_a_backend_without_a_window_is_left_alone() -> None:
    """The app must start even when PuiKit does not give the window's handle."""
    assert minimize_to_tray(MemoryBackend(width=10, height=5)) is None


def test_the_main_window_of_puikit_hides() -> None:
    """The handle comes from inside PuiKit, so an update of it can break this."""
    backend = create_backend(
        "gui", width=20, height=5, title="keyrein test", style=WindowStyle(tool=True), start_hidden=True
    )
    backend.open()
    watch = minimize_to_tray(backend)
    try:
        assert watch is not None
        hwnd = user32.FindWindowW("PuiKitWindowClass", "keyrein test")
        user32.SetWindowPos(hwnd, None, OFF_SCREEN, OFF_SCREEN, 0, 0, SWP_NOSIZE_NOZORDER_NOACTIVATE)
        user32.ShowWindow(hwnd, SW_SHOWNA)
        assert backend.main_window.is_visible()
        user32.SendMessageW(hwnd, WM_SYSCOMMAND, SC_MINIMIZE, 0)
        assert not backend.main_window.is_visible()
        assert not user32.IsIconic(hwnd)
    finally:
        if watch is not None:
            watch.remove()
        backend.close()
