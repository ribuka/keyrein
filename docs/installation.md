# Installation

English \| [日本語](installation.ja.md)

## Requirements

- Windows 11. Windows 10 has not been tried.
- For the exe, a 64-bit (x64) PC. Python is included.
- To run from source, [uv](https://docs.astral.sh/uv/) 0.14.0 or later, which provides Python.

keyrein does not connect to the internet by itself. The one exception is **Advanced > Sync Python Packages** in the
tray menu, which downloads the [extra libraries](configuration.md#extra-python-libraries) you list in `requirements.txt`.

## Running

### The exe

There is no installer. Unpack a zip and run it:

1. Download `keyrein-<version>-win-x64.zip` from
   [Releases](https://github.com/ribuka/keyrein/releases/latest). While the repository is private, sign in to GitHub
   with an account that can see it.
2. Unpack it to a folder you can write to.
3. Quit other keyboard remappers, then run `keyrein.exe` in the `keyrein` folder.

- The exe is not signed, so Windows SmartScreen may warn you the first time. Choose **More info > Run anyway**.
- When keyrein cannot start, a message box says why.
- Options such as `--config PATH` work as they do from source: `keyrein.exe --config PATH`.

To update, quit keyrein, delete everything in the `keyrein` folder except `config\`, and unpack the new zip over it. In
[portable mode](#portable-mode-windows), keep the files listed there too. If the file you name with `--config` is in the
`keyrein` folder, keep it and everything beside it that keyrein wrote (`clipboard.json`, `settings.json`) or you added
(`extensions\`, `requirements.txt`). `config\keymap.yml` is replaced, so put your own
assignments in `config\keymap.local.yml`. An old configuration in Python (in portable mode, `config.py` beside
`keyrein.exe`) is no longer read, but keep it until you have moved it to [YAML](keymap.md).

### From source

```powershell
git clone https://github.com/ribuka/keyrein.git
cd keyrein

# Quit other keyboard remappers first. The first run also installs the dependencies
uv run --no-dev keyrein
```

### Once it runs

- With the default configuration, the left Windows key holds a layer: shortcuts such as Win+E stop working (Win+L and
  Win+G still work). The right Windows key does nothing, and the right Alt is the menu key.
  [How to undo it](keymap.md#既定の設定で変わるキー) (in Japanese).
- An icon appears in the tray. Closing the console window leaves keyrein running there.
- Keys of a window that runs as administrator cannot be changed unless keyrein runs as administrator too. This is how
  Windows works.

## Data files

The configuration is in `config/`, beside `keyrein.exe` or in the cloned folder. The app state is in
`%LOCALAPPDATA%\keyrein\`. The clipboard history ([in Japanese](keymap.md#クリップボードの履歴)) is saved there too, but only when
`max_items` is 1 or more and `persist: true` is set. Started with `--config PATH`, everything is beside that config file,
except that a `--dev` run always keeps the history and the state in `%LOCALAPPDATA%\keyrein-dev\`.

| File | Contents |
|---|---|
| `config/keymap.local.yml` | Your configuration: a copy of `config/keymap.yml` to edit ([how to write it](keymap.md), in Japanese). When it exists, only this one is read |
| `config/keymap.yml` | The default configuration |
| `config/extensions/` | Actions of your own, offered by the list `actions` ([in Japanese](keymap.md#一覧の窓)) |
| `config/diagnostics/` | Reports written from the **Advanced** menu |
| `%LOCALAPPDATA%\keyrein\clipboard.json` | The clipboard history, only when `max_items` is 1 or more and `persist: true` is set |
| `%LOCALAPPDATA%\keyrein\settings.json` | App state, such as whether the console is shown |

When keyrein is slow, choose **Advanced > Start Profiling** and then **Stop Profiling** while it is, and attach the
[report](configuration.md#profiling) to a [keyrein issue](https://github.com/ribuka/keyrein/issues).

### Portable mode (Windows)

With a `keymap.yml` beside `keyrein.exe`, keyrein reads that file and keeps everything beside it: `clipboard.json`,
`settings.json`, `extensions\` and `requirements.txt`. Nothing in `config\` is read then, not even `keymap.local.yml`.
Delete that `keymap.yml` to go back.

## Reading the documents from Keyhac

The user documents other than this page and [keymap.md](keymap.md) came from Keyhac and keep its names and paths. What
they say about writing the configuration in Python does not apply: keyrein reads [YAML](keymap.md) only. Read the rest
as follows:

| In the documents | In keyrein |
|---|---|
| Keyhac (the app) | keyrein |
| `~/.keyhac/config.py` | `config/keymap.local.yml`, in YAML |
| `~/.keyhac/extensions/` and other files beside the configuration | Under `config/` |
| `~/.keyhac/clipboard.json`, `~/.keyhac/settings.json` | Under `%LOCALAPPDATA%\keyrein\` |
| AI integration (the MCP server) | Not available |

## Privacy notes

- keyrein receives every key you press and stores none. Only a keyboard macro being recorded is kept, in memory.
- Started with `-d`, it shows the keys you press in the console.
- **The clipboard history is off: what you copy is neither recorded nor saved.** To use it, put this in the
  configuration. What a password manager marks as concealed is not recorded even then.

  ```yaml
  clipboard_history:
    max_items: 500 # how many to keep; with this alone, in memory only
    persist: true # also save them to disk
  ```

- Loading a configuration that does not save the history deletes the `clipboard.json` saved before.

## Uninstalling

Quit keyrein, then delete the `keyrein` folder you unpacked or the cloned folder, which holds your configuration too,
and `%LOCALAPPDATA%\keyrein`.
