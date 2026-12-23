"""keyrein's shared key assignments, the ones in git.

keyrein runs one file of this folder, the first that exists:

1. keymap.dev.py    only with --dev; for trying something in this worktree
2. keymap.local.py  your own; every worktree shares the main one's
3. keymap.py        this file

The files are not merged. To start your own, copy this file to keymap.local.py.
How to write one: docs/configuration.md
"""


def configure(keymap):
    """Hold Muhenkan (the key left of Space on a Japanese keyboard) for arrows."""
    keymap.define_modifier(29, "User0")

    everywhere = keymap.define_keytable(focus_path_pattern="*")
    everywhere["User0-J"] = "Left"
    everywhere["User0-K"] = "Down"
    everywhere["User0-I"] = "Up"
    everywhere["User0-L"] = "Right"
