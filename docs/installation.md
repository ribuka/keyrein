# Installation

English \| [日本語](installation.ja.md)

## Requirements

- Windows 11. Windows 10 has not been tried.
- [uv](https://docs.astral.sh/uv/) 0.14.0 or later, which provides Python.

keyrein does not connect to the internet by itself. The one exception is **Advanced > Sync Python Packages** in the
tray menu, which downloads the [extra libraries](configuration.md#extra-python-libraries) you list in `requirements.txt`.

## Running

There is no exe or installer yet. Run it from source:

```powershell
git clone https://github.com/ribuka/keyrein.git
cd keyrein
uv sync

# Quit other keyboard remappers first
uv run keyrein
```

- An icon appears in the tray. Closing the console window leaves keyrein running there.
- Keys of a window that runs as administrator cannot be changed unless keyrein runs as administrator too. This is how
  Windows works.

## Data files

Everything is in `~/.keyrein/`, or beside the config file when started with `--config PATH`.

| File | Contents |
|---|---|
| `config.py` | Your configuration, created from the template on first run |
| `extensions/` | Your own Python modules, importable from `config.py` |
| `clipboard.json` | The clipboard history |
| `settings.json` | App state, such as whether the console is shown |
| `diagnostics/` | Reports written from the **Advanced** menu |

When keyrein is slow, choose **Advanced > Start Profiling** and then **Stop Profiling** while it is, and attach the
[report](configuration.md#profiling) to a [keyrein issue](https://github.com/ribuka/keyrein/issues).

### Portable mode (Windows)

A `config.py` beside the exe keeps the configuration and the history there. keyrein has no exe yet, so this does not
apply; use `--config PATH` to keep them somewhere else.

## Privacy notes

- keyrein receives every key you press and stores none. Only a keyboard macro being recorded is kept, in memory.
- Started with `-d`, it shows the keys you press in the console.
- **The clipboard history is saved to disk**, except what a password manager marks as concealed. To keep it in memory
  only, put this in `config.py`:

  ```python
  keymap.clipboard_history.persist = False
  ```

## Uninstalling

Quit keyrein, then delete the cloned folder and `~/.keyrein`.
