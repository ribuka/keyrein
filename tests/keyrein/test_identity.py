"""keyrein's name, version, and data folder, as the user and an AI agent see them."""

import ast
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from keyhac.core import paths
from keyhac.core.clipboard_history import ClipboardHistory
from keyhac.core.settings import Settings
from keyrein.identity import version_text

ROOT = Path(__file__).resolve().parents[2]
KEYHAC = ROOT / "keyhac"


def test_the_version_names_both_keyrein_and_the_keyhac_it_is_based_on() -> None:
    """A report must tell which Keyhac a build came from, not only its own version."""
    own = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert version_text("2.10.1") == f"keyrein {own} (Keyhac 2.10.1)"


def test_help_introduces_the_app_as_keyrein() -> None:
    """The usage line shows the command the user typed, not Keyhac's."""
    result = subprocess.run(
        [sys.executable, "-m", "keyhac", "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert result.stdout.startswith("usage: keyrein ")


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the user's home at an empty folder.

    Returns
    -------
    Path
        The folder.
    """
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    return tmp_path


def test_everything_is_kept_in_the_keyrein_folder_by_default(home: Path) -> None:
    """The files must not mix with those of a Keyhac on the same PC."""
    folder = home / ".keyrein"
    assert Path(paths.resolve().config_path) == folder / "config.py"
    assert Path(Settings().filename) == folder / "settings.json"
    assert Path(ClipboardHistory(provider=None).filename) == folder / "clipboard.json"


def _shown_strings(source: str) -> Iterator[str]:
    """Yield the string constants of a module that are not docstrings.

    Parameters
    ----------
    source : str
        The module's source code.

    Yields
    ------
    str
        Each constant.
    """
    tree = ast.parse(source)
    scopes = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, scopes) and node.body and isinstance(node.body[0], ast.Expr)
    }
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            yield node.value


def test_nothing_sends_the_user_or_an_agent_to_the_keyhac_folder() -> None:
    """An update merged from Keyhac can bring back ``~/.keyhac``, where keyrein reads nothing.

    The config template and the skill are read as they are, so all their text counts.
    """
    texts = {
        path: [path.read_text(encoding="utf-8")]
        for path in KEYHAC.glob("skills/**/*.md")
    }
    for path in KEYHAC.rglob("*.py"):
        if "mac" not in path.parts:
            texts[path] = list(_shown_strings(path.read_text(encoding="utf-8")))
    template = KEYHAC / "_config.py"
    texts[template] = [template.read_text(encoding="utf-8")]

    wrong = [
        str(path.relative_to(ROOT))
        for path, strings in texts.items()
        if any(".keyhac" in text for text in strings)
    ]
    assert wrong == []


def test_user_documents_do_not_send_the_reader_to_keyhacs_project() -> None:
    """A keyrein user must not download Keyhac or report keyrein's problems there.

    An update merged from Keyhac can bring such a link back.
    """
    places = re.compile(
        r"crftwr/keyhac/(releases|issues|discussions|security)|crftwr\.github\.io|crftwr/tap|apps\.microsoft\.com"
    )
    documents = [
        *ROOT.glob("*.md"),
        *ROOT.glob("docs/*.md"),
        *ROOT.glob(".github/**/*.yml"),
    ]
    assert ROOT / "docs" / "installation.md" in documents
    wrong = [
        str(path.relative_to(ROOT))
        for path in documents
        if places.search(path.read_text(encoding="utf-8"))
    ]
    assert wrong == []
