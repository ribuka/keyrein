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
SHARED_CONFIG_NAME = "keymap.yml"

#: The names of a key assignment file end with one of these.
CONFIG_SUFFIXES = (".yml", ".yaml")


class ConfigPathError(Exception):
    """keyrein cannot start with the configuration it was told to use."""


class MissingConfigError(ConfigPathError):
    """The configuration every copy of keyrein comes with is not there."""


class NotYamlError(ConfigPathError):
    """The given configuration is not a key assignment file, by its name."""


def is_yaml(path: str) -> bool:
    """Say whether a configuration is a key assignment file.

    Args:
        path: The path of the configuration.

    Returns:
        False for one in Python, which only Keyhac's own tests and tools run.
    """
    return Path(path).suffix.lower() in CONFIG_SUFFIXES


def check_config_argument(path: str | None) -> None:
    """Refuse a ``--config`` that is not a key assignment file.

    Args:
        path: The argument; None when it was not given.

    Raises:
        NotYamlError: When the name says it is something else.
    """
    if path is not None and not is_yaml(path):
        raise NotYamlError(
            f"keyrein reads its key assignments from a .yml file: {path}"
        )


def shared_config(directory: Path | None = None) -> Path:
    """Locate the configuration every checkout and every exe has.

    Args:
        directory: The folder it is in; ``CONFIG_DIR`` when None.

    Returns:
        Its path, whether it exists or not.
    """
    return (directory or CONFIG_DIR) / SHARED_CONFIG_NAME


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
    shared = shared_config(directory)
    if not shared.is_file():
        raise MissingConfigError(
            f"keyrein needs its shared configuration: {shared} not found"
        )
    candidates = (shared.with_name(name) for name in edition.config_names)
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
