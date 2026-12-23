"""The file that tells an MCP client where the server is, token included.

It is in the checkout's ``config/``, unlike Keyhac's, which is in the user's
profile. So the folder does not keep other accounts out, and a dev and an
everyday keyrein started from the same worktree share the file.
"""

import ctypes
import json
import msvcrt
import os
import time
from collections.abc import Callable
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
kernel32.SetFileInformationByHandle.argtypes = (
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
)
kernel32.SetFileInformationByHandle.restype = wintypes.BOOL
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
_GENERIC_READ = 0x80000000
_GENERIC_WRITE = 0x40000000
_DELETE = 0x00010000
_FILE_SHARE_READ = 1
_CREATE_NEW = 1
_OPEN_EXISTING = 3
_FILE_DISPOSITION_INFO = 4
_FILE_ATTRIBUTE_NORMAL = 0x80
_INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

#: How long to wait for a file in use. The main thread waits, and with it every
#: key, so this stays below the time limit of a key hook (300 ms).
_IN_USE_SECONDS = 0.2
_RETRY_SECONDS = 0.005


def publish(path: str, endpoint: dict[str, object]) -> None:
    """Write the file, replacing the one of a server started earlier.

    Args:
        path: The file.
        endpoint: What to write as JSON: ``token``, ``port``, and the rest.

    Raises:
        OSError: When another process keeps the file open, or the folder cannot
            be written to.
    """

    def replace() -> int:
        # Written over, a file would keep the access rights it was made with.
        Path(path).unlink(missing_ok=True)
        return _create_private(path)

    with os.fdopen(_retry_while_in_use(replace), "w", encoding="utf-8") as file:
        json.dump(endpoint, file)


def withdraw(path: str, token: str) -> None:
    """Delete the file, unless another server has published its own since.

    Args:
        path: The file.
        token: The token of the server that is stopping.
    """

    def delete_own() -> None:
        # Nobody can replace the file between the look and the deletion: this
        # handle does not share the right to delete it, which that takes.
        descriptor = _open(path, _GENERIC_READ | _DELETE, _OPEN_EXISTING)
        with os.fdopen(descriptor, encoding="utf-8") as file:
            if json.load(file)["token"] == token:
                _delete_on_close(file.fileno())

    with suppress(OSError, ValueError, KeyError, TypeError):
        _retry_while_in_use(delete_own)


def _retry_while_in_use[T](attempt: Callable[[], T]) -> T:
    """Call a function again while another process has the file open.

    The bridge of an MCP client opens it on every request, for an instant.

    Args:
        attempt: The function.

    Returns:
        What it returned.
    """
    deadline = time.monotonic() + _IN_USE_SECONDS
    while True:
        try:
            return attempt()
        except (PermissionError, FileExistsError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(_RETRY_SECONDS)


def _create_private(path: str) -> int:
    """Create a file only this user, administrators, and Windows can open.

    Args:
        path: The file, which must not exist.

    Returns:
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
        return _open(path, _GENERIC_WRITE, _CREATE_NEW, attributes)
    finally:
        kernel32.LocalFree(descriptor)


def _open(
    path: str,
    access: int,
    disposition: int,
    attributes: _SecurityAttributes | None = None,
) -> int:
    """Open a file that others may read meanwhile, but not write or delete.

    Args:
        path: The file.
        access: The rights to open it with.
        disposition: Whether to create it.
        attributes: The access rights of a file it creates.

    Returns:
        A file descriptor.
    """
    handle = kernel32.CreateFileW(
        path,
        access,
        _FILE_SHARE_READ,
        ctypes.byref(attributes) if attributes is not None else None,
        disposition,
        _FILE_ATTRIBUTE_NORMAL,
        None,
    )
    _check(handle != _INVALID_HANDLE_VALUE)
    return msvcrt.open_osfhandle(
        handle, os.O_WRONLY if access & _GENERIC_WRITE else os.O_RDONLY
    )


def _delete_on_close(descriptor: int) -> None:
    """Have Windows delete an open file when it is closed.

    Args:
        descriptor: The file, opened with the right to delete it.
    """
    delete = wintypes.BOOL(True)
    _check(
        kernel32.SetFileInformationByHandle(
            msvcrt.get_osfhandle(descriptor),
            _FILE_DISPOSITION_INFO,
            ctypes.byref(delete),
            ctypes.sizeof(delete),
        )
    )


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
