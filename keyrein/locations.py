"""Where an edition of keyrein reads its configuration and keeps its state.

The configuration is written by people and lives in ``config/``, in the source
checkout or beside keyrein.exe. The state is written by the app, holds what the user
copied, and stays out of it.
"""

import os
from pathlib import Path

from keyrein.identity import Edition

#: ``config/`` of the checkout this code runs from.
CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"

#: The configuration every checkout and every exe has; the others are not in git.
SHARED_CONFIG_NAME = "keymap.py"


class MissingConfigError(Exception):
    """The configuration every copy of keyrein comes with is not there."""


def find_config(edition: Edition, directory: Path | None = None) -> Path:
    """Choose the configuration file to run.

    Args:
        edition: The edition that will run it.
        directory: The folder to look in; ``CONFIG_DIR`` when None.

    Returns:
        The first of the edition's files that exists. The others are not read.

    Raises:
        MissingConfigError: When the folder does not hold the shared configuration.
    """
    directory = directory or CONFIG_DIR
    shared = directory / SHARED_CONFIG_NAME
    if not shared.is_file():
        raise MissingConfigError(
            f"keyrein needs its shared configuration: {shared} not found"
        )
    candidates = (directory / name for name in edition.config_names)
    return next((path for path in candidates if path.is_file()), shared)


def state_dir(edition: Edition) -> Path:
    """Say where the edition keeps the clipboard history and the app settings.

    Args:
        edition: The edition.

    Returns:
        Its folder under ``%LOCALAPPDATA%``, which may not exist yet.
    """
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / "AppData" / "Local"
    return base / edition.state_dir_name
