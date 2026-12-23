"""The file that tells an MCP client where the server is, token included.

It is in the checkout's ``config/``, unlike Keyhac's, which is in the user's
profile. So the folder does not keep other accounts out, and a dev and an
everyday keyrein started from the same worktree share the file.
"""

import ctypes
import json
import msvcrt
import os
from contextlib import suppress
from ctypes import wintypes
from pathlib import Path

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)


class _SecurityAttributes(ctypes.Structure):
    _fields_ = (
        ("nLength", wintypes.DWORD),
        ("lpSecurityDescriptor", wintypes.LPVOID),
        ("bInheritHandle", wintypes.BOOL),
    )


kernel32.GetCurrentProcess.argtypes = ()
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.LocalFree.argtypes = (wintypes.LPVOID,)
kernel32.LocalFree.restype = wintypes.LPVOID
kernel32.CreateFileW.argtypes = (
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.POINTER(_SecurityAttributes),
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
)
kernel32.CreateFileW.restype = wintypes.HANDLE
advapi32.OpenProcessToken.argtypes = (
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.HANDLE),
)
advapi32.OpenProcessToken.restype = wintypes.BOOL
advapi32.GetTokenInformation.argtypes = (
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
)
advapi32.GetTokenInformation.restype = wintypes.BOOL
advapi32.ConvertSidToStringSidW.argtypes = (
    wintypes.LPVOID,
    ctypes.POINTER(wintypes.LPVOID),
)
advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = (
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.LPVOID),
    ctypes.POINTER(wintypes.DWORD),
)
advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL

_TOKEN_QUERY = 0x0008
_TOKEN_USER = 1
_MAX_TOKEN_USER_SIZE = 256
_SDDL_REVISION_1 = 1
_GENERIC_WRITE = 0x40000000
_FILE_SHARE_READ = 1
_CREATE_NEW = 1
_FILE_ATTRIBUTE_NORMAL = 0x80
_INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value


def publish(path: str, endpoint: dict[str, object]) -> None:
    """Write the file, replacing the one of a server started earlier.

    Parameters
    ----------
    path : str
        The file.
    endpoint : dict[str, object]
        What to write as JSON: ``token``, ``port``, and the rest.
    """
    # Written over, a file would keep the access rights it was made with.
    Path(path).unlink(missing_ok=True)
    with os.fdopen(_create_private(path), "w", encoding="utf-8") as file:
        json.dump(endpoint, file)


def withdraw(path: str, token: str) -> None:
    """Delete the file, unless another server has published its own since.

    Parameters
    ----------
    path : str
        The file.
    token : str
        The token of the server that is stopping.
    """
    with suppress(OSError, ValueError, KeyError, TypeError):
        published = json.loads(Path(path).read_text(encoding="utf-8"))
        if published["token"] == token:
            Path(path).unlink()


def _create_private(path: str) -> int:
    """Create a file only this user, administrators, and Windows can open.

    Parameters
    ----------
    path : str
        The file, which must not exist.

    Returns
    -------
    int
        A file descriptor open for writing.
    """
    # P: protected, so that the folder adds nothing. FA: full access for
    # SY (Windows itself), BA (administrators), and the user.
    sddl = f"D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;{_user_sid()})"
    descriptor = wintypes.LPVOID()
    _check(
        advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl, _SDDL_REVISION_1, ctypes.byref(descriptor), None
        )
    )
    try:
        attributes = _SecurityAttributes(
            ctypes.sizeof(_SecurityAttributes), descriptor, False
        )
        handle = kernel32.CreateFileW(
            path,
            _GENERIC_WRITE,
            _FILE_SHARE_READ,
            ctypes.byref(attributes),
            _CREATE_NEW,
            _FILE_ATTRIBUTE_NORMAL,
            None,
        )
        _check(handle != _INVALID_HANDLE_VALUE)
    finally:
        kernel32.LocalFree(descriptor)
    return msvcrt.open_osfhandle(handle, os.O_WRONLY)


def _user_sid() -> str:
    """Return the security identifier of the user this process runs as."""
    token = wintypes.HANDLE()
    _check(
        advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)
        )
    )
    try:
        # A TOKEN_USER starts with a pointer to the SID, which follows it.
        user = ctypes.create_string_buffer(_MAX_TOKEN_USER_SIZE)
        size = wintypes.DWORD()
        _check(
            advapi32.GetTokenInformation(
                token, _TOKEN_USER, user, len(user), ctypes.byref(size)
            )
        )
    finally:
        kernel32.CloseHandle(token)
    text = wintypes.LPVOID()
    _check(
        advapi32.ConvertSidToStringSidW(
            wintypes.LPVOID.from_buffer(user), ctypes.byref(text)
        )
    )
    try:
        return ctypes.wstring_at(text)
    finally:
        kernel32.LocalFree(text)


def _check(succeeded: bool) -> None:
    """Raise the error of the Windows call that just failed."""
    if not succeeded:
        raise ctypes.WinError(ctypes.get_last_error())
