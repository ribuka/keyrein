"""Where Keyhac keeps config.py and the state files that live beside it.

One directory holds everything: ``config.py``, ``extensions/``,
``clipboard.json``, ``settings.json``.  Three ways it is chosen, first match
winning:

1. **An explicit** ``--config PATH`` — the state files sit beside the named
   config, so a sandboxed or experimental run cannot touch the real
   ``~/.keyhac``.
2. **Portable mode (Windows)** — a ``keymap.yml`` sitting next to
   ``Keyhac.exe`` makes the bundle's own directory the data directory.  This
   is keyhac-win 1.x's portable mode, unchanged in spirit: Keyhac on a USB
   stick carries its configuration and its clipboard history with it and
   writes nothing into the user profile.  Dropping a ``keymap.yml`` next to the
   exe is the whole opt-in; deleting it reverts to ``~/.keyhac``.
3. ``config/`` of the source checkout, or beside the exe — the default, with
   ``clipboard.json`` and ``settings.json`` under ``%LOCALAPPDATA%``
   (``keyrein/locations.py``).

Portable mode has no macOS counterpart: an ``.app`` bundle is a signed,
read-only artifact that Gatekeeper re-validates, so writing state inside it is
not an option there.

Path resolution only — no OS calls.  The Windows-only first-run migration
offer that reads :func:`legacy_windows_data_dir` lives in
``keyhac/platform/win/migrate.py``, since it needs a message box.
"""

import os
import sys
from pathlib import Path

from keyrein import locations
from keyrein.identity import EVERYDAY, Edition

#: The configuration script's filename, in every mode.
CONFIG_NAME = "config.py"

#: Directory the Windows launcher assembles Keyhac's own code into, relative to
#: the bundle root (windows_app/build.ps1 step 4; see launcher.c's layout map).
#: Its presence is what identifies a bundle root — see :func:`bundle_dir`.
_BUNDLE_APP_MARKER = os.path.join("app", "keyhac")

#: keyhac-win 1.x's data directory, under %APPDATA%.
_LEGACY_WIN_DIRNAME = "Keyhac"


class Paths:
    """The resolved config path and the directory holding it."""

    def __init__(self, config_path: str, portable: bool = False,
                 state_dir: str | None = None):
        self.config_path = os.path.abspath(config_path)
        self.data_dir = os.path.dirname(self.config_path)
        self.portable = portable
        self.state_dir = state_dir or self.data_dir

    def state_file(self, name: str) -> str:
        """A state file (clipboard.json, settings.json)."""
        return os.path.join(self.state_dir, name)

    def __repr__(self) -> str:
        return (f"Paths(config_path={self.config_path!r}, "
                f"portable={self.portable!r})")


def default_data_dir() -> str:
    """``%LOCALAPPDATA%\\keyrein`` — where keyrein keeps its state unless told
    otherwise."""
    return str(locations.state_dir(EVERYDAY))


def bundle_dir() -> str | None:
    """The directory holding ``Keyhac.exe`` when running from the Windows
    bundle, else None.

    Identified by the bundle's *layout* (``<root>\\app\\keyhac\\``) rather than
    by the executable's name: a user who renamed ``Keyhac.exe`` still gets
    portable mode, and running from source — where ``sys.executable`` is a
    plain (possibly venv) ``python.exe`` — never mistakes the interpreter's
    directory for a bundle root.

    The interpreter's *parent* directory is tried as well, because the bundle
    runs code from two places and only one of them sits at the root.
    ``Keyhac.exe`` is at ``<root>``; the MCP bridge runs
    ``<root>\\runtime\\python.exe``, and asking only about that directory found
    no ``app\\keyhac`` under it — so portable mode was invisible to the bridge,
    which then looked for ``mcp.json`` in ``~/.keyhac`` while the daemon two
    feet away had published it beside the exe. Every stdio client hit that:
    "Keyhac's MCP endpoint is not available", with Keyhac plainly running.
    """
    if sys.platform != "win32":
        return None
    executable = getattr(sys, "executable", "") or ""
    if not executable:
        return None
    root = os.path.dirname(os.path.abspath(executable))
    for candidate in (root, os.path.dirname(root)):
        if os.path.isdir(os.path.join(candidate, _BUNDLE_APP_MARKER)):
            return candidate
    return None


def portable_dir() -> str | None:
    """The bundle directory when it holds a ``keymap.yml`` (portable mode is
    on), else None.  Presence of that file is the entire opt-in."""
    root = bundle_dir()
    if root is None:
        return None
    if os.path.isfile(os.path.join(root, locations.SHARED_CONFIG_NAME)):
        return root
    return None


def legacy_windows_data_dir() -> str | None:
    """``%APPDATA%\\Keyhac`` — keyhac-win 1.x's data directory — when it
    exists, else None.  Keyhac 2 never reads from it; it is only the source
    offered on a first run (see ``platform/win/migrate.py``)."""
    if sys.platform != "win32":
        return None
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    legacy = os.path.join(appdata, _LEGACY_WIN_DIRNAME)
    return legacy if os.path.isdir(legacy) else None


def _config_dir() -> Path | None:
    """``config`` beside the exe, or None from source: there
    :func:`locations.find_config` knows the checkout's."""
    root = bundle_dir()
    return None if root is None else Path(root, "config")


def shared_config() -> str:
    """The configuration a new one is copied from."""
    return str(locations.shared_config(_config_dir()))


def resolve(config_arg: str | None = None, edition: Edition = EVERYDAY) -> Paths:
    """Decide where this run reads and writes.  ``config_arg`` is ``--config``
    as given on the command line (None when it was not).  Every other edition
    than the everyday one keeps its state in its own folder even then: its
    ``--config`` may name a file in the checkout, where the clipboard history
    does not belong."""
    state_dir = str(locations.state_dir(edition))
    if edition is not EVERYDAY:
        return Paths(config_arg or str(locations.find_config(edition, _config_dir())),
                     state_dir=state_dir)
    if config_arg:
        return Paths(config_arg)
    portable = portable_dir()
    if portable is not None:
        return Paths(os.path.join(portable, locations.SHARED_CONFIG_NAME), portable=True)
    return Paths(str(locations.find_config(edition, _config_dir())),
                 state_dir=state_dir)
