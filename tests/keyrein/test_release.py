"""The release steps (``packaging/release.py``) and the workflows that run them."""

import importlib.util
import json
import re
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
TAG = "v9.9.9"
ZIP = "keyrein-9.9.9-win-x64.zip"
PUBLISH = ["publish", "--tag", TAG, "--zip", ZIP]


def _load_release() -> ModuleType:
    """Load ``packaging/release.py``, which is not in a package.

    Returns:
        The module.
    """
    spec = importlib.util.spec_from_file_location(
        "keyrein_release", ROOT / "packaging" / "release.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = _load_release()


class FakeGh:
    """A ``gh`` that records the commands and keeps the state of one release."""

    def __init__(self, state: str, fail: str | None = None) -> None:
        """Start with a release in this state.

        Args:
            state: ``none``, ``draft`` or ``published``.
            fail: The ``gh release`` subcommand that fails, such as ``upload``.
        """
        self.state = state
        self.fail = fail
        self.calls: list[str] = []

    def __call__(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        """Run a ``gh release`` command against the fake release.

        Args:
            args: The arguments after ``gh``.

        Returns:
            The result the real ``gh`` would give.
        """
        assert args[0] == "release"
        assert args[2] == TAG
        command = args[1]
        self.calls.append(command)
        if command == self.fail:
            return subprocess.CompletedProcess(args, 1, "", "HTTP 502")
        if command == "view":
            return self._view(args)
        if command == "create":
            assert self.state == "none"
            assert args[3:] == [
                "--draft",
                "--verify-tag",
                "--title",
                TAG,
                "--generate-notes",
            ]
            self.state = "draft"
        elif command == "upload":
            assert self.state != "none"
            assert args[3:] == [ZIP, "--clobber"]
        elif command == "edit":
            assert args[3:] == ["--draft=false"]
            self.state = "published"
        return subprocess.CompletedProcess(args, 0, "", "")

    def _view(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        """Answer ``gh release view``.

        Args:
            args: The arguments after ``gh``.

        Returns:
            The result the real ``gh`` would give.
        """
        if self.state == "none":
            return subprocess.CompletedProcess(args, 1, "", "release not found\n")
        out = json.dumps({"isDraft": self.state == "draft"})
        return subprocess.CompletedProcess(args, 0, out, "")


@pytest.mark.parametrize(
    ("state", "calls"),
    [
        ("none", ["view", "create", "upload", "edit"]),
        ("draft", ["view", "upload", "edit"]),
        ("published", ["view", "upload"]),
    ],
)
def test_the_zip_is_attached_before_the_release_is_published(
    state: str, calls: list[str]
) -> None:
    """A draft left by a failed run is reused; a published one gets the zip only."""
    gh = FakeGh(state)
    assert release.main(PUBLISH, gh=gh) == 0
    assert gh.calls == calls
    assert gh.state == "published"


@pytest.mark.parametrize(
    ("state", "fail", "calls", "left"),
    [
        ("none", "view", ["view"], "none"),
        ("none", "create", ["view", "create"], "none"),
        ("none", "upload", ["view", "create", "upload"], "draft"),
        ("none", "edit", ["view", "create", "upload", "edit"], "draft"),
        ("draft", "view", ["view"], "draft"),
        ("draft", "upload", ["view", "upload"], "draft"),
        ("draft", "edit", ["view", "upload", "edit"], "draft"),
        ("published", "view", ["view"], "published"),
        ("published", "upload", ["view", "upload"], "published"),
    ],
)
def test_a_failure_stops_before_the_release_is_published(
    capsys: pytest.CaptureFixture[str],
    state: str,
    fail: str,
    calls: list[str],
    left: str,
) -> None:
    """Also a failure to read the state, which must not count as no release."""
    gh = FakeGh(state, fail)
    assert release.main(PUBLISH, gh=gh) == 1
    assert gh.calls == calls
    assert gh.state == left
    assert "HTTP 502" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("state", "event", "build"),
    [
        ("none", "push", "true"),
        ("draft", "push", "true"),
        ("published", "push", "false"),
        ("none", "workflow_dispatch", "true"),
        ("draft", "workflow_dispatch", "true"),
        ("published", "workflow_dispatch", "true"),
    ],
)
def test_only_a_push_for_a_published_release_skips_the_build(
    capsys: pytest.CaptureFixture[str], state: str, event: str, build: str
) -> None:
    """The output is what release.yml passes to the next jobs."""
    gh = FakeGh(state)
    assert release.main(["state", "--tag", TAG, "--event", event], gh=gh) == 0
    assert capsys.readouterr().out.splitlines() == [f"state={state}", f"build={build}"]
    assert gh.calls == ["view"]


def test_an_unreadable_state_stops_the_run(capsys: pytest.CaptureFixture[str]) -> None:
    """Nothing is printed that the next jobs could take for an answer."""
    gh = FakeGh("published", fail="view")
    assert release.main(["state", "--tag", TAG, "--event", "push"], gh=gh) == 1
    assert capsys.readouterr().out == ""


def _workflow(name: str) -> str:
    """Read a workflow without its comments.

    Args:
        name: The file in ``.github/workflows/``.

    Returns:
        Its lines.
    """
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    return re.sub(r"^ *#.*\n", "", text, flags=re.MULTILINE)


def _block(text: str, key: str, indent: int = 0) -> str:
    """Cut out what belongs to a key of a workflow.

    Args:
        text: The workflow, or a block of it.
        key: The key.
        indent: How many spaces are before the key.

    Returns:
        The lines under the key, up to the next key at its level.
    """
    space = " " * indent
    match = re.search(
        rf"^{space}{key}:\n((?:{space} .*\n|\n)*)", text, flags=re.MULTILINE
    )
    assert match is not None, key
    return match.group(1)


def test_a_release_starts_only_from_main() -> None:
    """A pull request builds nothing, and a manual run elsewhere makes no tag."""
    text = _workflow("release.yml")
    assert _block(text, "on").split() == (
        [
            "workflow_dispatch:",
            "push:",
            "branches:",
            "-",
            "main",
            "paths:",
            "-",
            "VERSION",
        ]
    )
    tag = _block(_block(text, "jobs"), "tag", 2)
    assert "    if: github.ref == 'refs/heads/main'\n" in tag
    triggers = re.findall(
        r"^  (\w+):", _block(_workflow("exe.yml"), "on"), re.MULTILINE
    )
    assert triggers == ["workflow_call"]


def test_publishing_needs_a_tag_and_a_checked_zip() -> None:
    """Without an ``if:``, a job runs only when every job it needs succeeded."""
    jobs = _block(_workflow("release.yml"), "jobs")
    exe = _block(jobs, "exe", 2)
    assert "    needs: tag\n" in exe
    assert "    uses: ./.github/workflows/exe.yml\n" in exe
    assert "      ref: ${{ needs.tag.outputs.tag }}\n" in exe
    publish = _block(jobs, "publish", 2)
    assert "    needs: [tag, exe]\n" in publish
    assert not re.search(r"^    if:", publish, re.MULTILINE)
    assert "packaging/release.py publish" in publish


def test_the_zip_is_checked_before_it_is_handed_on() -> None:
    """A zip that does not start must not reach the publish job."""
    steps = _workflow("exe.yml")
    assert (
        steps.index("build.ps1 -Zip")
        < steps.index("packaging/smoke.py")
        < steps.index("actions/upload-artifact")
    )
