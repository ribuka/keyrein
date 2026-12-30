"""The settings of the development commands (``devtools/settings.py``)."""

from pathlib import Path

import pytest

from devtools import settings

SHARED = """
[run]
where = "here"
minutes = 20

[other]
name = "日本語"
"""


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Make a folder that holds the shared file.

    Returns:
        The folder.
    """
    (tmp_path / settings.SHARED_NAME).write_text(SHARED, encoding="utf-8")
    return tmp_path


def _write_local(folder: Path, text: str) -> None:
    """Write the user's own file.

    Args:
        folder: The folder of the settings.
        text: What to write.
    """
    (folder / settings.LOCAL_NAME).write_text(text, encoding="utf-8")


def test_without_a_local_file_the_shared_one_holds(folder: Path) -> None:
    """Someone who has just cloned the repository has no file of their own."""
    assert settings.load(folder) == {
        "run": {"where": "here", "minutes": 20},
        "other": {"name": "日本語"},
    }


def test_a_local_setting_replaces_only_itself(folder: Path) -> None:
    """The others under the same heading keep their defaults."""
    _write_local(folder, '[run]\nwhere = "there"\n')
    assert settings.load(folder) == {
        "run": {"where": "there", "minutes": 20},
        "other": {"name": "日本語"},
    }


def test_an_empty_local_file_changes_nothing(folder: Path) -> None:
    """It is the same as having none."""
    shared = settings.load(folder)
    _write_local(folder, "")
    assert settings.load(folder) == shared


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('[run]\nwheer = "there"\n', "no setting run.wheer"),
        ("[missing]\n", "no setting missing"),
        ('[run]\nminutes = "20"\n', "run.minutes has to be of type int"),
        ("[run]\nminutes = true\n", "run.minutes has to be of type int"),
        ("run = 1\n", "run has to be of type dict"),
        ("[run\n", settings.LOCAL_NAME),
    ],
)
def test_a_mistake_in_the_local_file_is_reported(
    folder: Path, text: str, message: str
) -> None:
    """Ignored, a misspelled setting would leave the default in use without a word."""
    _write_local(folder, text)
    with pytest.raises(settings.SettingsError, match=message):
        settings.load(folder)


def test_a_missing_shared_file_is_reported(tmp_path: Path) -> None:
    """The message names the file."""
    with pytest.raises(settings.SettingsError, match=settings.SHARED_NAME):
        settings.load(tmp_path)
