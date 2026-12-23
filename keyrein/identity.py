"""What keyrein is called, and the names it takes on this PC because of that.

Keyhac's code reads its name from here instead of spelling it out, so this
module imports nothing from `keyhac`.
"""

from importlib.metadata import version

APP_NAME = "keyrein"

#: Where users read the documents and report problems.
REPOSITORY_URL = "https://github.com/ribuka/keyrein"

#: The folder in the user's home that holds config.py and the state files.
DATA_DIR_NAME = ".keyrein"

#: The Windows mutex that keeps a second keyrein from starting in a session.
INSTANCE_MUTEX_NAME = "keyrein.SingleInstance"


def version_text(keyhac_version: str) -> str:
    """Say which build is running.

    Parameters
    ----------
    keyhac_version : str
        The version of Keyhac this build is based on.

    Returns
    -------
    str
        Both versions, such as ``keyrein 0.1.0 (Keyhac 2.10.1)``.
    """
    return f"{APP_NAME} {version(APP_NAME)} (Keyhac {keyhac_version})"
