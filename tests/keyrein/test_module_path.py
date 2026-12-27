"""How often the path of a loaded module is resolved, and to what."""

import _winapi
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

from keyhac.core import keymap
from keyhac.core.keymap import Keymap
from keyrein.module_path import real_path


@pytest.fixture
def resolved(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record every path given to `os.path.realpath`.

    Returns:
        The paths, in the order they were resolved.
    """
    paths: list[str] = []
    realpath = os.path.realpath

    def record(path: str) -> str:
        """Note the path, then resolve it as usual."""
        paths.append(path)
        return realpath(path)

    monkeypatch.setattr(os.path, "realpath", record)
    return paths


@pytest.fixture
def extension(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Make a module of ``extensions/``, and undo what loading does to the process.

    Returns:
        The module, not in `sys.modules` yet.
    """
    file = tmp_path / "extensions" / "module_path_extension.py"
    file.parent.mkdir()
    file.touch()
    module = ModuleType(file.stem)
    module.__file__ = str(file)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "modules", sys.modules.copy())
    monkeypatch.setattr(keymap, "_extension_stamps", {})
    return module


def load(extension: ModuleType) -> None:
    """Do what a load of the configuration does with ``extensions/``."""
    directory = str(Path(str(extension.__file__)).parent)
    Keymap._prepare_extensions(directory)
    assert extension.__name__ not in sys.modules
    sys.modules[extension.__name__] = extension
    Keymap._stamp_extensions(directory)
    assert extension.__name__ in keymap._extension_stamps


def test_a_second_load_resolves_no_module_path_again(
    extension: ModuleType, resolved: list[str]
) -> None:
    """The modules are the same ones, so their paths are known from the first load."""
    load(extension)
    assert extension.__file__ in resolved
    resolved.clear()

    load(extension)

    files = {getattr(module, "__file__", None) for module in sys.modules.values()}
    assert resolved, "the directory itself is resolved on every load"
    assert files.isdisjoint(resolved)


def test_a_repointed_link_keeps_the_first_answer(tmp_path: Path) -> None:
    """A path is resolved through a link, and only a restart sees the link change."""
    first, second = tmp_path / "first", tmp_path / "second"
    for folder in (first, second):
        folder.mkdir()
        (folder / "module.py").touch()
    link = tmp_path / "link"
    path = str(link / "module.py")
    expected = str(first.resolve() / "module.py")
    _winapi.CreateJunction(str(first), str(link))
    assert real_path(path) == expected

    link.rmdir()
    _winapi.CreateJunction(str(second), str(link))

    assert Path(path).resolve() == second.resolve() / "module.py"
    assert real_path(path) == expected
