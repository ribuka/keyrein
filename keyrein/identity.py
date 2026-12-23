"""What keyrein is called, and the names each edition of it takes on this PC.

Keyhac's code reads its name from here instead of spelling it out, so this
module imports nothing from `keyhac`.
"""

from dataclasses import dataclass
from importlib.metadata import version

APP_NAME = "keyrein"

#: Where users read the documents and report problems.
REPOSITORY_URL = "https://github.com/ribuka/keyrein"


@dataclass(frozen=True)
class Edition:
    """One of the keyreins that can run side by side, and what is its own.

    Attributes
    ----------
    name : str
        What the user sees: the window title, the tray, the log.
    mutex_name : str
        The Windows mutex that keeps a second one from starting in a session.
        Its existence also tells others that this edition is running.
    state_dir_name : str
        The folder under ``%LOCALAPPDATA%`` for the clipboard history and the
        app settings.
    config_names : tuple[str, ...]
        The files in the checkout's ``config/`` this edition can run. Only the
        first that exists is read.
    tray_icon : str
        The idle tray icon, a file in ``keyhac/ui/assets/``.
    """

    name: str
    mutex_name: str
    state_dir_name: str
    config_names: tuple[str, ...]
    tray_icon: str


#: The one in daily use.
EVERYDAY = Edition(
    name=APP_NAME,
    mutex_name="keyrein.SingleInstance",
    state_dir_name="keyrein",
    config_names=("keymap.local.py", "keymap.py"),
    tray_icon="keyhac.ico",
)

#: ``--dev``: tried out while the everyday one stands aside.
DEV = Edition(
    name=f"{APP_NAME} (dev)",
    mutex_name="keyrein.SingleInstance.Dev",
    state_dir_name="keyrein-dev",
    config_names=("keymap.dev.py", *EVERYDAY.config_names),
    tray_icon="keyhac-dev.ico",
)


def version_text(keyhac_version: str, name: str = APP_NAME) -> str:
    """Say which build is running.

    Parameters
    ----------
    keyhac_version : str
        The version of Keyhac this build is based on.
    name : str
        The name of the edition.

    Returns
    -------
    str
        Both versions, such as ``keyrein 0.1.0 (Keyhac 2.10.1)``.
    """
    return f"{name} {version(APP_NAME)} (Keyhac {keyhac_version})"
