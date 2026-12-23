"""Where an edition of keyrein reads its configuration and keeps its state.

The configuration is written by people and lives in the source checkout. The
state is written by the app, holds what the user copied, and stays out of it.
"""

import os
from pathlib import Path

from keyrein.identity import Edition

#: ``config/`` of the checkout this code runs from.
CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"

#: The configuration every checkout has; the others are not in git.
SHARED_CONFIG_NAME = "keymap.py"


class NoCheckoutError(Exception):
    """keyrein does not run from a source checkout, so it has no ``config/``."""


def find_config(edition: Edition, directory: Path | None = None) -> Path:
    """Choose the configuration file to run.

    Parameters
    ----------
    edition : Edition
        The edition that will run it.
    directory : Path | None
        The folder to look in; ``CONFIG_DIR`` when None.

    Returns
    -------
    Path
        The first of the edition's files that exists. The others are not read.

    Raises
    ------
    NoCheckoutError
        When the folder does not hold the shared configuration.
    """
    directory = directory or CONFIG_DIR
    shared = directory / SHARED_CONFIG_NAME
    if not shared.is_file():
        raise NoCheckoutError(f"keyrein needs a source checkout: {shared} not found")
    candidates = (directory / name for name in edition.config_names)
    return next((path for path in candidates if path.is_file()), shared)


def state_dir(edition: Edition) -> Path:
    """Say where the edition keeps the clipboard history and the app settings.

    Parameters
    ----------
    edition : Edition
        The edition.

    Returns
    -------
    Path
        Its folder under ``%LOCALAPPDATA%``, which may not exist yet.
    """
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / "AppData" / "Local"
    return base / edition.state_dir_name
