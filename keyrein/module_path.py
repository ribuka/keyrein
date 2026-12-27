"""Finds where the file of a loaded module really is, looking only once per path.

Each load of the configuration asks this for every module in the process, and
asking Windows each time took most of the time of a load.
"""

import os
from functools import cache


@cache
def real_path(path: str) -> str:
    """Resolve the links in a module's path, and keep the answer until exit.

    A link that is made or repointed later is not noticed before a restart.

    Args:
        path: The module's ``__file__``.

    Returns:
        What `os.path.realpath` gave the first time.
    """
    return os.path.realpath(path)
