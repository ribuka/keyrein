"""The everyday keyrein leaving the keys alone while the dev one runs.

Both see every key. Without this, a key the dev one fails to handle would be
handled by the everyday one, which hides the failure.
"""

import ctypes
from collections.abc import Callable
from ctypes import wintypes
from typing import TYPE_CHECKING

from keyhac.core import log
from keyhac.core.keymap import Keymap
from keyrein.identity import DEV

if TYPE_CHECKING:
    # keyhac must be imported before desktop_io, which importing this would not do.
    from desktop_io.platform.win.hook import WinInputHook

logger = log.getLogger("StandAside")

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenMutexW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
kernel32.OpenMutexW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
kernel32.CloseHandle.restype = wintypes.BOOL

_SYNCHRONIZE = 0x00100000
_ERROR_FILE_NOT_FOUND = 2


def mutex_exists(name: str) -> bool:
    """Say whether any process holds the named mutex open.

    Takes about 2 microseconds, so a key hook callback can ask. Windows closes
    the mutex however its process ends.

    Parameters
    ----------
    name : str
        The name of the mutex.

    Returns
    -------
    bool
        True also when the mutex cannot be opened for another reason than not
        existing, such as one made by a process running as administrator.
    """
    handle = kernel32.OpenMutexW(_SYNCHRONIZE, False, name)
    if handle:
        # Kept open, it would make the mutex outlive the process it stands for.
        kernel32.CloseHandle(handle)
        return True
    return ctypes.get_last_error() != _ERROR_FILE_NOT_FOUND


class StandAside:
    """Whether the everyday keyrein is standing aside, and the switch itself.

    Call `check` on the main thread: on every key, so that the first key after
    a switch is already right, and on a timer, so that a modifier the dev one
    left held is let go of without waiting for a key.

    Attributes
    ----------
    active : bool
        Whether the last check found the dev keyrein running.
    """

    def __init__(
        self, keymap: Keymap, hook: "WinInputHook", dev_is_running: Callable[[], bool]
    ) -> None:
        """Start out handling the keys.

        Parameters
        ----------
        keymap : Keymap
            The engine that stands aside.
        hook : WinInputHook
            Its keyboard hook.
        dev_is_running : Callable[[], bool]
            Asked on every check.
        """
        self.active = False
        self._keymap = keymap
        self._hook = hook
        self._dev_is_running = dev_is_running

    def check(self) -> bool:
        """Follow the dev keyrein's start or end.

        Returns
        -------
        bool
            Whether to leave the keys alone now.
        """
        running = self._dev_is_running()
        if running != self.active:
            self.active = running
            self._forget_held_keys()
            if running:
                logger.info(f"Keys pass through while {DEV.name} is running.")
            else:
                logger.info(f"{DEV.name} has stopped; handling keys again.")
        return running

    def _forget_held_keys(self) -> None:
        """Drop every state that waits for a key up the engine may never see."""
        keymap = self._keymap
        with keymap._lock:
            keymap._on_hook_restored()
            keymap._last_keydown = None
            keymap._leave_multi_stroke()
        if self._hook.installed:
            self._hook.release_stuck_modifiers()
