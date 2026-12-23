"""Decide and carry out the GitHub release steps of ``.github/workflows/release.yml``.

Two commands, each run with ``uv run --no-project packaging/release.py``:

- ``state --tag v<VERSION> --event <push|workflow_dispatch>`` prints, as
  ``key=value`` lines for ``$GITHUB_OUTPUT``, the state of the tag's release
  (``none``, ``draft`` or ``published``) and whether to build the exe. A push
  for a published release builds nothing; a manual run rebuilds it.
- ``publish --tag v<VERSION> --zip <zip>`` creates the release as a draft
  when there is none (it reuses a draft left by an earlier run), attaches the
  zip (replacing one of the same name) and then publishes the draft. When the
  release is already published, it only replaces the zip, and never leaves the
  release without one. If a step fails, it stops with exit code 1 before the
  release is published.

``gh`` needs ``GH_TOKEN`` and, outside a checkout, ``GH_REPO``.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

Gh = Callable[[list[str]], subprocess.CompletedProcess[str]]

NONE = "none"
DRAFT = "draft"
PUBLISHED = "published"


class GhError(RuntimeError):
    """A ``gh`` command that failed."""


def run_gh(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run ``gh``, capturing its output.

    Args:
        args: The arguments after ``gh``.

    Returns:
        The finished process; its exit code is not checked.
    """
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=False)


def _failure(args: list[str], done: subprocess.CompletedProcess[str]) -> GhError:
    """Describe a ``gh`` command that failed.

    Args:
        args: The arguments after ``gh``.
        done: The finished process.

    Returns:
        The error to raise.
    """
    command = " ".join(args)
    return GhError(f"gh {command} failed ({done.returncode}): {done.stderr.strip()}")


def _check(gh: Gh, args: list[str]) -> str:
    """Run ``gh`` and fail unless it exits with 0.

    Args:
        gh: Runs ``gh``.
        args: The arguments after ``gh``.

    Returns:
        Its standard output.

    Raises:
        GhError: When it exits with another code.
    """
    done = gh(args)
    if done.returncode != 0:
        raise _failure(args, done)
    return done.stdout


def release_state(gh: Gh, tag: str) -> str:
    """Read the state of the release of a tag.

    Args:
        gh: Runs ``gh``.
        tag: The tag, ``v<VERSION>``.

    Returns:
        ``none`` when the tag has no release, ``draft`` or ``published``.

    Raises:
        GhError: When ``gh`` fails for another reason than a missing release.
    """
    args = ["release", "view", tag, "--json", "isDraft"]
    done = gh(args)
    if done.returncode != 0:
        if "release not found" in done.stderr:
            return NONE
        raise _failure(args, done)
    return DRAFT if json.loads(done.stdout)["isDraft"] else PUBLISHED


def should_build(state: str, event: str) -> bool:
    """Tell whether a run builds and attaches the exe.

    Args:
        state: The state of the release, from `release_state`.
        event: The event of the run, ``push`` or ``workflow_dispatch``.

    Returns:
        False only for a push when the release is already published.
    """
    return not (state == PUBLISHED and event == "push")


def _assets(gh: Gh, tag: str) -> dict[str, dict[str, str]]:
    """List the files attached to a release.

    Args:
        gh: Runs ``gh``.
        tag: The tag of the release.

    Returns:
        What GitHub knows about each file, by name.
    """
    out = _check(gh, ["release", "view", tag, "--json", "assets"])
    return {asset["name"]: asset for asset in json.loads(out)["assets"]}


def _rename_staged(gh: Gh, tag: str, staged: str, final: str) -> None:
    """Give the uploaded new zip its final name, in place of the old one.

    Args:
        gh: Runs ``gh``.
        tag: The tag of the release.
        staged: The name the new zip was uploaded under.
        final: The name it gets.
    """
    assets = _assets(gh, tag)
    if final in assets:
        _check(gh, ["release", "delete-asset", tag, final, "--yes"])
    url = assets[staged]["apiUrl"]
    _check(gh, ["api", "--method", "PATCH", url, "-f", f"name={final}"])


def _replace_zip(gh: Gh, tag: str, zip_path: Path) -> None:
    """Replace the zip of a published release, which users may be downloading.

    ``--clobber`` deletes the old file before it uploads the new one, so a failed
    upload would leave none. Here the new one is uploaded under another name first,
    and a file is deleted only while the other name holds a whole zip.

    Args:
        gh: Runs ``gh``.
        tag: The tag of the release.
        zip_path: The new zip.

    Raises:
        GhError: When a ``gh`` command fails; a zip that was there is then still
            there, under one of the two names.
    """
    final = zip_path.name
    staged = f"{zip_path.stem}.new.zip"
    assets = _assets(gh, tag)
    # An upload that failed can leave an empty file in another state.
    whole = {name for name, asset in assets.items() if asset["state"] == "uploaded"}
    if final not in whole:
        if staged not in whole:
            _check(gh, ["release", "upload", tag, str(zip_path), "--clobber"])
            if staged in assets:
                _check(gh, ["release", "delete-asset", tag, staged, "--yes"])
            return
        # An earlier run stopped before the renaming.
        _rename_staged(gh, tag, staged, final)
    with tempfile.TemporaryDirectory() as folder:
        copy = shutil.copyfile(zip_path, Path(folder) / staged)
        _check(gh, ["release", "upload", tag, str(copy), "--clobber"])
    _rename_staged(gh, tag, staged, final)


def publish(gh: Gh, tag: str, zip_path: Path) -> None:
    """Attach the zip to the release of a tag and publish it.

    Args:
        gh: Runs ``gh``.
        tag: The tag, ``v<VERSION>``. It must exist on GitHub.
        zip_path: The zip to attach.

    Raises:
        GhError: When a ``gh`` command fails; the release is then not published.
    """
    state = release_state(gh, tag)
    if state == PUBLISHED:
        _replace_zip(gh, tag, zip_path)
        return
    if state == NONE:
        create = ["release", "create", tag, "--draft", "--verify-tag"]
        _check(gh, [*create, "--title", tag, "--generate-notes"])
    _check(gh, ["release", "upload", tag, str(zip_path), "--clobber"])
    _check(gh, ["release", "edit", tag, "--draft=false"])


def main(argv: Sequence[str] | None = None, gh: Gh = run_gh) -> int:
    """Run a command.

    Args:
        argv: The arguments; those of the process when None.
        gh: Runs ``gh``; tests pass one that records the commands.

    Returns:
        The exit code: 0 on success, 1 when a ``gh`` command failed.
    """
    parser = argparse.ArgumentParser(description="Release steps of release.yml.")
    commands = parser.add_subparsers(dest="command", required=True)
    state_parser = commands.add_parser("state")
    state_parser.add_argument("--tag", required=True)
    state_parser.add_argument(
        "--event", required=True, choices=["push", "workflow_dispatch"]
    )
    publish_parser = commands.add_parser("publish")
    publish_parser.add_argument("--tag", required=True)
    publish_parser.add_argument("--zip", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        if args.command == "state":
            state = release_state(gh, args.tag)
            print(f"state={state}")
            print(f"build={str(should_build(state, args.event)).lower()}")
        else:
            publish(gh, args.tag, args.zip)
    except GhError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
