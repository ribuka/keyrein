"""The settings of the development commands: ``config/develop.toml`` and your own on top.

``develop.toml`` is in git and names every setting with its default.
``develop.local.toml`` beside it is not, and replaces single settings.
"""

import tomllib
from pathlib import Path
from typing import Any

from keyrein.locations import CONFIG_DIR

SHARED_NAME = "develop.toml"
LOCAL_NAME = "develop.local.toml"


class SettingsError(Exception):
    """A settings file cannot be used."""


def _read(path: Path) -> dict[str, Any]:
    """Read one file.

    Args:
        path: The file.

    Returns:
        What it holds.

    Raises:
        SettingsError: When it cannot be read or is not TOML.
    """
    try:
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise SettingsError(f"{path}: {error}") from error


def _override(
    shared: dict[str, Any], local: dict[str, Any], heading: str = ""
) -> dict[str, Any]:
    """Replace the settings that the local file names.

    Args:
        shared: The defaults, which name every setting there is.
        local: The settings to replace.
        heading: Where these are in the file, for the error.

    Returns:
        The settings to use.

    Raises:
        SettingsError: When a local setting does not exist or has another type.
    """
    merged = dict(shared)
    for name, value in local.items():
        where = f"{heading}{name}"
        if name not in shared:
            raise SettingsError(f"{LOCAL_NAME}: {SHARED_NAME} has no setting {where}")
        default = shared[name]
        if type(value) is not type(default):
            expected = type(default).__name__
            raise SettingsError(f"{LOCAL_NAME}: {where} has to be of type {expected}")
        merged[name] = (
            _override(default, value, f"{where}.")
            if isinstance(default, dict)
            else value
        )
    return merged


def load(directory: Path | None = None) -> dict[str, Any]:
    """Read the settings to use.

    Args:
        directory: The folder of the two files; ``CONFIG_DIR`` when None.

    Returns:
        The shared settings, with the local ones in place of theirs.

    Raises:
        SettingsError: When a file cannot be used.
    """
    folder = directory or CONFIG_DIR
    shared = _read(folder / SHARED_NAME)
    local = folder / LOCAL_NAME
    return _override(shared, _read(local)) if local.is_file() else shared
