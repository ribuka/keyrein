"""Loads the key assignment file again when it is saved, and shows how that went.

Off until it is switched on in the tray menu. Reload Config and the start of the
app load the file on their own, and show nothing.
"""

import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from desktop_io.vk import get_key_names
from keyrein.identity import APP_NAME
from keyrein.keymap_file import KeymapFileError, read_keymap
from keyrein.yaml_config import last_read, loading

if TYPE_CHECKING:
    from keyhac.core.keymap import Keymap
    from keyhac.core.settings import Settings

#: Where the choice is kept in the settings of the app.
_SETTING = "reload_config_on_save"
#: Seconds from one look at the file to the next.
_INTERVAL = 0.5
#: How long the result is shown, in seconds.
_SUCCESS_SECONDS = 2
_FAILURE_SECONDS = 4


class _Seen(NamedTuple):
    """The file as it was at one look.

    Attributes:
        stamp: The time it was changed and its size.
        content: What was in it.
    """

    stamp: tuple[int, int]
    content: bytes


class ReloadOnSave:
    """Watches the file in use, and has the engine load it when it was changed.

    Call `check` on the main thread, on a timer that is faster than the looks at
    the file.
    """

    def __init__(
        self,
        keymap: "Keymap",
        settings: "Settings",
        stands_aside: Callable[[], bool],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Go on as the last run of the app ended.

        Args:
            keymap: The engine, which has loaded the file, or has failed to.
            settings: Keeps whether this is on.
            stands_aside: Says whether the keys are left to the dev keyrein now.
            clock: Tells the time in seconds.
        """
        self._keymap = keymap
        self._settings = settings
        self._stands_aside = stands_aside
        self._clock = clock
        self._path = Path(keymap._config_path)
        self._next_look = clock()
        self._seen: _Seen | None = None
        # Whether to load the file even when it is the one in effect.
        self._must_load = False

    @property
    def is_on(self) -> bool:
        """Whether saving the file loads it."""
        return self._settings.get(_SETTING, False) is True

    def toggle(self) -> None:
        """Switch it on or off, for the next start too.

        Switching it on loads the file, which can have changed meanwhile: at once,
        or as soon as `check` finds that it can be done.
        """
        turns_on = not self.is_on
        self._settings.set(_SETTING, turns_on)
        self._must_load = turns_on
        self._seen = None
        if turns_on:
            self._next_look = self._clock() + _INTERVAL
            self._look()
            self._load_if_due()

    def check(self) -> None:
        """Look at the file when it is time to, and load it when it is to be."""
        now = self._clock()
        if not self.is_on or now < self._next_look:
            return
        self._next_look = now + _INTERVAL
        before = self._seen
        self._look()
        # Twice the same, or it can be one that is still being written.
        if before and self._seen and before.content == self._seen.content:
            self._load_if_due()

    def _look(self) -> None:
        """Note what is in the file now, or that it cannot be read."""
        try:
            stat = self._path.stat()
        except OSError:
            self._seen = None
            return
        stamp = (stat.st_mtime_ns, stat.st_size)
        if self._seen is None or self._seen.stamp != stamp:
            content = self._read()
            self._seen = None if content is None else _Seen(stamp, content)

    def _read(self) -> bytes | None:
        """Read the file.

        Returns:
            Its content, or None when it cannot be read. An editor can delete it for
            a moment while it saves.
        """
        try:
            return self._path.read_bytes()
        except OSError:
            return None

    def _load_if_due(self) -> None:
        """Load what was seen last, unless it is in effect or has to wait.

        When the file is no longer what was seen, it is looked at anew.
        """
        if self._seen is None:
            return
        content = self._seen.content
        config_path = self._keymap._config_path
        if content == last_read(config_path) and not self._must_load:
            return
        if self._stands_aside() or self._holds_modifier():
            return
        if self._read() != content:
            self._seen = None
            return
        # What was read last is what is loaded. The engine is too late to find that the
        # file changed: it has dropped what it was sending by then, and logs a failure.
        self._must_load = False
        with loading(config_path, content):
            succeeded = self._keymap.configure()
        self._show_result(content, succeeded)

    def _holds_modifier(self) -> bool:
        """Say whether loading would let go of a key the user holds."""
        keymap = self._keymap
        hook = keymap._hook
        # Without its hook, the engine is not told of a release, and lets go of nothing.
        # One that is not decided yet can hold a layer, and its tap would be lost.
        is_held = keymap._modifier != 0 or keymap.hold_wait.is_waiting
        if hook.installed and is_held:
            return True
        return any(hook.is_pressed(code) for code in get_key_names().modifier_vk_map)

    def _show_result(self, content: bytes, succeeded: bool) -> None:
        """Show for a moment how loading went.

        Args:
            content: What was loaded.
            succeeded: Whether the file is in effect.
        """
        if succeeded:
            text, seconds = "Config reloaded", _SUCCESS_SECONDS
        else:
            count = self._count_mistakes(content)
            mistakes = f": {count} mistake{'s' if count > 1 else ''}" if count else ""
            text = f"Config not reloaded{mistakes} (see the console)"
            seconds = _FAILURE_SECONDS
        # The user interface adds it to the engine.
        pop = getattr(self._keymap, "pop_balloon", None)
        if pop is not None:
            pop(APP_NAME, text, seconds)

    def _count_mistakes(self, content: bytes) -> int:
        """Count the mistakes the engine found.

        Args:
            content: What it could not load.

        Returns:
            Their number; 0 when it failed for another reason.
        """
        try:
            read_keymap(self._path, content)
        except KeymapFileError as error:
            return len(error.problems)
        except Exception:  # noqa: BLE001 - the engine has met it too, and logged it
            return 0
        return 0
