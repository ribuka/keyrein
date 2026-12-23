"""The release steps (``packaging/release.py``) and the workflows that run them."""

import importlib.util
import itertools
import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
TAG = "v9.9.9"
ZIP = "keyrein-9.9.9-win-x64.zip"
STAGED = "keyrein-9.9.9-win-x64.new.zip"

#: The content of a file whose upload failed: listed, but not downloadable.
BROKEN = "broken"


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

    def __init__(
        self,
        state: str,
        fail: str | None = None,
        assets: dict[str, str] | None = None,
    ) -> None:
        """Start with a release in this state.

        Args:
            state: ``none``, ``draft`` or ``published``.
            fail: The command that fails, such as ``upload`` or ``api``.
            assets: The content of each file attached to the release, by name.
        """
        self.state = state
        self.fail = fail
        self.assets = dict(assets or {})
        self.calls: list[str] = []

    def __call__(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        """Run a command against the fake release.

        Args:
            args: The arguments after ``gh``.

        Returns:
            The result the real ``gh`` would give.
        """
        command = args[0]
        if command == "release":
            assert args[2] == TAG
            command = args[1]
        self.calls.append(command)
        failed = command == self.fail
        if command == "upload" and "--clobber" in args:
            # As the real one does: the old file goes before the upload.
            self.assets.pop(Path(args[3]).name, None)
        if failed:
            if command == "upload":
                self.assets[Path(args[3]).name] = BROKEN
            return subprocess.CompletedProcess(args, 1, "", "HTTP 502")
        if command == "view" and self.state == "none":
            return subprocess.CompletedProcess(args, 1, "", "release not found\n")
        out = getattr(self, "_" + command.replace("-", "_"))(args)
        return subprocess.CompletedProcess(args, 0, out or "", "")

    def _view(self, args: list[str]) -> str:
        """Answer with the one field asked for."""
        if args[3:] == ["--json", "isDraft"]:
            return json.dumps({"isDraft": self.state == "draft"})
        assert args[3:] == ["--json", "assets"]
        assets = [
            {
                "name": name,
                "apiUrl": f"url/{name}",
                "state": "starter" if content == BROKEN else "uploaded",
            }
            for name, content in self.assets.items()
        ]
        return json.dumps({"assets": assets})

    def can_download(self) -> bool:
        """Say whether a user can get a zip, under either name."""
        return any(content != BROKEN for content in self.assets.values())

    def _create(self, args: list[str]) -> None:
        """Make the draft."""
        assert self.state == "none"
        expected = ["--draft", "--verify-tag", "--title", TAG, "--generate-notes"]
        assert args[3:] == expected
        self.state = "draft"

    def _upload(self, args: list[str]) -> None:
        """Attach a file, which must not be there any more."""
        assert self.state != "none"
        file = Path(args[3])
        assert file.name not in self.assets
        self.assets[file.name] = file.read_text(encoding="utf-8")

    def _delete_asset(self, args: list[str]) -> None:
        """Remove a file."""
        assert args[4:] == ["--yes"]
        del self.assets[args[3]]

    def _api(self, args: list[str]) -> None:
        """Rename a file."""
        assert args[1:3] == ["--method", "PATCH"]
        assert args[4] == "-f"
        new = args[5].removeprefix("name=")
        assert new not in self.assets
        self.assets[new] = self.assets.pop(args[3].removeprefix("url/"))

    def _edit(self, args: list[str]) -> None:
        """Publish the draft."""
        assert args[3:] == ["--draft=false"]
        self.state = "published"


@pytest.fixture
def publish(tmp_path: Path) -> Callable[[FakeGh], int]:
    """Provide a function that runs ``release.py publish`` with a new zip.

    Returns:
        Takes the fake ``gh`` and returns the exit code.
    """
    new = tmp_path / ZIP
    new.write_text("new", encoding="utf-8")
    return lambda gh: release.main(["publish", "--tag", TAG, "--zip", str(new)], gh=gh)


@pytest.mark.parametrize(
    ("state", "assets", "calls"),
    [
        ("none", {}, ["view", "create", "upload", "edit"]),
        ("draft", {}, ["view", "upload", "edit"]),
        ("draft", {ZIP: "old"}, ["view", "upload", "edit"]),
        ("draft", {ZIP: BROKEN}, ["view", "upload", "edit"]),
    ],
)
def test_the_zip_is_attached_before_the_release_is_published(
    publish: Callable[[FakeGh], int],
    state: str,
    assets: dict[str, str],
    calls: list[str],
) -> None:
    """A draft left by a failed run is reused, with or without a zip."""
    gh = FakeGh(state, assets=assets)
    assert publish(gh) == 0
    assert gh.calls == calls
    assert gh.state == "published"
    assert gh.assets == {ZIP: "new"}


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
    ],
)
def test_a_failure_stops_before_the_release_is_published(
    publish: Callable[[FakeGh], int],
    capsys: pytest.CaptureFixture[str],
    state: str,
    fail: str,
    calls: list[str],
    left: str,
) -> None:
    """Also a failure to read the state, which must not count as no release."""
    gh = FakeGh(state, fail)
    assert publish(gh) == 1
    assert gh.calls == calls
    assert gh.state == left
    assert "HTTP 502" in capsys.readouterr().err


#: What a published release can hold: each file whole, broken or not there.
ATTACHED = [
    {name: text for name, text in ((ZIP, final), (STAGED, staged)) if text}
    for final in ("old", BROKEN, None)
    for staged in ("old", BROKEN, None)
]


@pytest.mark.parametrize("assets", ATTACHED, ids=str)
def test_a_published_release_only_gets_the_new_zip(
    publish: Callable[[FakeGh], int], assets: dict[str, str]
) -> None:
    """Whatever earlier runs that failed left behind is gone."""
    gh = FakeGh("published", assets=assets)
    assert publish(gh) == 0
    assert gh.assets == {ZIP: "new"}
    assert not {"create", "edit"} & set(gh.calls)


@pytest.mark.parametrize(
    "assets", [a for a in ATTACHED if "old" in a.values()], ids=str
)
@pytest.mark.parametrize(
    "fails",
    list(itertools.product(["view", "upload", "delete-asset", "api"], repeat=2)),
    ids="+".join,
)
def test_a_published_release_is_never_left_without_a_zip(
    publish: Callable[[FakeGh], int], fails: tuple[str, ...], assets: dict[str, str]
) -> None:
    """However often the replacement fails and is run again."""
    gh = FakeGh("published", assets=assets)
    for fail in fails:
        gh.fail = fail
        gh.calls.clear()
        assert publish(gh) == (1 if fail in gh.calls else 0)
        assert gh.can_download()
    gh.fail = None
    assert publish(gh) == 0
    assert gh.assets == {ZIP: "new"}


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
