# instructions

- A repository for keyrein: a keyboard remapper for Windows, configured in YAML and built to work over Remote Desktop. It is a fork of [Keyhac 2](https://github.com/crftwr/keyhac).
- Always respond in Japanese.
- Windows is the only target; macOS is out of scope. The macOS-only files of Keyhac are removed: do not bring them back. Leave the macOS branches in the files shared with Windows as they are: do not fix, extend, or delete them ([docs/spec/upstream.md](docs/spec/upstream.md)).
- User-facing text in the app is English, as in Keyhac. The root `README.md` is Japanese only.
- `docs/spec/` holds design decisions (with their reasons) and verified facts, one file per area. Before changing code, read the files for the area: [docs/spec/README.md](docs/spec/README.md) lists them and when to read each.
  - When you are making a change on a branch and a decision is made or a fact is verified (including measurement results), update the file for its area in the same change.
  - Add a file only when no area fits, and add its row to the table in `docs/spec/README.md`.
  - When you replace a decision or remove a feature, move the old decision's sentences to `docs/spec/history.md` in the same change (create it the first time).
  - For investigation, questions, or review requests, leave `docs/spec/` unchanged and report findings in your reply (or an Issue comment).
- The rest of `docs/` came from Keyhac: the user manual, the API reference, and the developer notes in `docs/dev/`. Where it disagrees with `docs/spec/` or this file, these two win.
- Coding rules for every language (keeping the code easy to change): [.agents/docs/common/coding.md](.agents/docs/common/coding.md)

## Two kinds of code

- keyrein's own code is `keyrein/`, `devtools/` (commands for development), `packaging/` (the scripts that check the exe and publish a release), and `tests/keyrein/`. Every rule of `.agents/docs/common/` applies to it.
  - This code is in development (0.x), and nothing outside the repository depends on its import paths or APIs. When you rename or move something, update every caller and delete the old name instead of leaving a compatibility layer, deprecated alias, or re-export behind.
- Everything else came from Keyhac, and we keep merging its updates. Every line changed there can conflict with the next update, so for this code the following replaces the common rules:
  - Change it when keyrein needs it, and keep the change small: put new logic in `keyrein/` and call it from there.
  - Do not refactor, rename, or reformat it, and keep its aliases and re-exports.
  - Follow the style of the file you are in. Docstrings of the config-facing API are Google style, because the API reference is generated from them.
  - ruff and ty do not check it.
- Working on Keyhac's code, or merging an update from it: [docs/spec/upstream.md](docs/spec/upstream.md)

## Rules of the engine

- A key hook callback decides within the time limit of Windows, on the main thread. Move slow work off it (`ThreadedAction`, then `call_on_main_thread`): Windows removes a hook that takes too long, without telling the app.
- `desktop_io/` does not import `keyhac` or `keyrein`.
- `keyhac/core/`, and `desktop_io/` outside `platform/`, do not import OS modules. Reach the OS through the interfaces of `desktop_io/platform/`.
- Declare `argtypes` and `restype` for every ctypes prototype: the default return type cuts 64-bit handles short.
- Some behavior that looks odd is relied on. Before simplifying the engine, read the list in [docs/dev/design-notes.md](docs/dev/design-notes.md).

## Working tree

- Do not edit, create, or delete tracked files on the local `main` branch unless the user explicitly asks for that edit on `main`.
  - Investigation-only requests are read-only: no file edits at all, except scratch files under `tmp/<task-name>/`.
  - If a code or doc change seems necessary, propose it and wait for instructions, or create a branch or worktree first.

## Pull requests from a fork

- Do not run the code of an unmerged pull request from a fork on a PC of the user (this one, or the one behind `run_on = "ssh"`) until the user explicitly allows it for that pull request: its author cannot push to this repository, and the code runs with the user's rights.
  - It is from a fork when `gh pr view <number> --json isCrossRepository` says `true`. When you cannot find out, treat it as one.
  - Read it with `gh pr diff <number>` instead. A request to look at or review the pull request is not a permission to run it.
  - Running it includes the tests, the app, the commands of `devtools/`, the scripts of the pull request, `uv sync` and any `uv run` (they build the project with its settings, so lint and type check count too), and starting an agent in its checkout, which would follow the `AGENTS.md` of the pull request. It makes no difference whether the code was checked out, cherry-picked, or applied as a patch.
  - Do not push its commits to a branch of `origin` without that permission either: `run_on = "ssh"` would then accept them.
  - The permission covers the commits up to the head the pull request had at that time. Ask again when new ones arrive.
  - Why the commands cannot stop this by themselves, and where such a pull request must not be checked out: [docs/spec/development.md](docs/spec/development.md)

## Python

- Run Python through `uv run -m` (for example `uv run -m pytest`), not `python -m`: uv runs the project's locked environment, while `python` is whichever interpreter is on PATH.
- Coding rules: [.agents/docs/common/python.md](.agents/docs/common/python.md)

## Tests

- Adding or changing tests: [.agents/docs/common/testing.md](.agents/docs/common/testing.md)
- Running pytest (a targeted run, the Codex sandbox): [.agents/docs/common/pytest.md](.agents/docs/common/pytest.md)
- Do not pass `--desktop` on the development PC: those tests send real keys, move windows, and replace the clipboard while the user is working. Ask the user first.
  - To run them without the development PC, use `uv run -m devtools.desktop_tests`. Where it runs them is set in `config/develop.toml` and `config/develop.local.toml` ([docs/spec/development.md](docs/spec/development.md)).
  - When a pull request changes `desktop_io/platform/win/` or `keyhac/platform/win/`, run that command once before merging: other tests rarely catch a bug in the direct calls to the Windows API.
  - A runner of GitHub has no Japanese IME. To check the IME, the command has to run with `run_on = "ssh"`.
- CI (`.github/workflows/ci.yml`) runs the verification commands below on pull requests and on `main`. Run them before pushing too: GitHub does not block a merge when CI fails.

### Verification commands

- Run lint: `uv run -m ruff check .`
- Run type check: `uv run -m ty check`
- Run tests: `uv run -m pytest -m "not slow" --tb=short -q`
  - It takes about three minutes in one process. Splitting the test files over a few processes at the same time is fine.

## Docs

- Writing READMEs and docs (read before editing any README.md, a file under docs/, AGENTS.md, or a file under .agents/docs/): [.agents/docs/common/docs.md](.agents/docs/common/docs.md)

## Github

- Commit: [.agents/docs/common/commit.md](.agents/docs/common/commit.md)
- Merge a branch that holds a merge from Keyhac with a merge commit, never by squash or rebase: they cut the shared history that later updates need.

## Temporary files

- Create all temporary scripts and investigation files under `tmp/<task-name>/` at the repository root (one subdirectory per task), never directly in `tmp/`.
- When the task is complete, delete only the files you created, then the empty `tmp/<task-name>/` with `rmdir`. Leave `tmp/` itself and other subdirectories in place: other agents may be using them.
