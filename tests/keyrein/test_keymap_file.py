"""What is a mistake in a key assignment file, and how the user is told."""

import logging
from collections.abc import Callable
from pathlib import Path

import pytest

from keyhac.core.clipboard_history import ClipboardHistory
from keyrein.keymap_actions import DoubleTap
from keyrein.keymap_file import read_keymap_file
from tests.keyrein.conftest import Keyboard

ACTIONS = (
    "text, date, ime, show, move_window, snap_window, activate_window, activate_app, "
    "then, balloon"
)
HISTORY = "clipboard_history: {max_items: 1}\n"
OFF = "cannot be shown: the clipboard history is off (set its max_items above 0)"
HOLDS = "keys:\n  Muhenkan: {hold: {layer: A}}\n"


@pytest.fixture
def complaints(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> Callable[[str | bytes], list[str]]:
    """Provide a function that loads a wrong file, and lists what it is told.

    Returns:
        Takes the content of ``keymap.local.yml``.
    """

    def load(content: str | bytes) -> list[str]:
        """Load it, and check that there is no traceback around the list."""
        path = tmp_path / "keymap.local.yml"
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        caplog.clear()
        assert not Keyboard(path).loaded
        errors = [
            record.getMessage()
            for record in caplog.records
            if record.levelno >= logging.ERROR
        ]
        assert len(errors) == 2
        assert errors[1] == (
            "The previous key tables stay active until the configuration loads."
        )
        first, *problems = errors[0].splitlines()
        assert first == "Loading keymap.local.yml failed:"
        return [problem.removeprefix("  ") for problem in problems]

    return load


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        # YAML itself
        ("keys: {\n  H: Left\n", "line 3: expected ',' or '}', but got '<stream end>'"),
        ("keys:\n\tH: Left", "line 2: found character '\\t' that cannot start any token"),
        ("keys: {}\n---\nkeys: {}", "line 2: but found another document"),
        (b"keys:\n  H: {text: \x82\xa0}", "line 2: the file is not in UTF-8"),
        ("keys:\n  H: {text: \x07}", "line 2: a control character cannot be used here"),
        ("keys:\n  H: *x", "line 2: found undefined alias 'x'"),
        # the shape of the file
        ("- H", "line 1: the file must be a list of 'name: value'"),
        ("\nkey: {}", "line 2: unknown item in the file: key"),
        ("keys:", "line 1: keys is empty"),
        ("keys: Left", "line 1: keys must be a list of 'name: value'"),
        ("keys: {}\nkeys: {}", "line 2: keys is already written on line 1"),
        ("keys:\n  [H]: Left", "line 2: a name in keys must be a single value"),
        ("keys:\n  '': Left", "line 2: a name in keys is empty"),
        # keys
        ("keys:\n  Lefft: H", "line 2: unknown key: Lefft"),
        ("keys:\n  H: Lefft", "line 2: unknown key: Lefft"),
        ("keys:\n  H: [A,\n    Lefft]", "line 3: unknown key: Lefft"),
        ("keys:\n  Crtl-H: Left", "line 2: unknown modifier: Crtl"),
        ("keys:\n  H: Crtl-Left", "line 2: unknown modifier: Crtl"),
        ("keys:\n  Ctrl-: Left", "line 2: unknown key: Ctrl-"),
        ("keys:\n  -H: Left", "line 2: unknown modifier: -H"),
        ("keys:\n  O-H: Left", "line 2: unknown modifier: O"),
        ("keys:\n  U-H: Left", "line 2: unknown modifier: U"),
        ("keys:\n  H: D-Left", "line 2: unknown modifier: D"),
        ("keys:\n  User0-H: Left", "line 2: unknown modifier: User0"),
        ("keys:\n  Cmd-H: Left", "line 2: unknown modifier: Cmd"),
        ("keys:\n  (0): Left", "line 2: unknown key: (0)"),
        ("keys:\n  (256): Left", "line 2: unknown key: (256)"),
        ("keys: {H: Left, H: Up}", "line 1: H is already assigned on line 1"),
        ("keys:\n  H: Left\n  h: Up", "line 3: h is already assigned on line 2"),
        (
            "keys:\n  Enter: A\n  Return: B",
            "line 3: Return is already assigned on line 2",
        ),
        ("keys:\n  C-A: B\n  Ctrl-A: C", "line 3: Ctrl-A is already assigned on line 2"),
        (
            "keys:\n  Ctrl-A: B\n  LCtrl-A: C",
            "line 3: LCtrl-A is already assigned on line 2",
        ),
        # actions
        ("keys:\n  H:", "line 2: an action is empty"),
        ("keys:\n  H: []", "line 2: the list is empty"),
        ("keys:\n  H: [A, [B]]", "line 2: a list cannot be in a list"),
        ("keys:\n  H: [A, block]", "line 2: block cannot be in a list"),
        ("keys:\n  H: {}", f"line 2: an action is one of {ACTIONS}"),
        ("keys:\n  H: {txt: a}", "line 2: unknown item in an action: txt"),
        (
            "keys:\n  H: {text: a, date: '%d'}",
            f"line 2: an action is one of {ACTIONS}",
        ),
        ("keys:\n  H: {text: }", "line 2: text is empty"),
        ("keys:\n  H: {text: [a]}", "line 2: text must be a single value"),
        ("keys:\n  H: {ime: On}", "line 2: ime must be on, off or toggle: On"),
        ("keys:\n  H: {text: a, distance: 5}", "line 2: distance cannot be beside text"),
        ("keys:\n  H: {distance: 5}", f"line 2: an action is one of {ACTIONS}"),
        # actions that cannot be in a list
        *(
            (f"keys:\n  H: [A, {word}]", f"line 2: {word} cannot be in a list")
            for word in ("minimize_window", "record_macro", "play_macro", "report_caret")
        ),
        *(
            (
                f"snippets: [{{text: a}}]\nkeys:\n  H: [A,\n    {{{action}}}]",
                "line 4: only keys, text, date, wait, ime: on and ime: off can be listed",
            )
            for action in (
                "ime: toggle",
                "show: snippets",
                "move_window: left",
                "snap_window: left",
                "activate_window: a",
                "activate_app: a",
                "then: {A: B}",
                "balloon: a",
            )
        ),
        (
            "keys:\n  H: &x\n    then:\n      A: [*x]",
            "line 2: only keys, text, date, wait, ime: on and ime: off can be listed",
        ),
        # windows
        (
            "keys:\n  H: {move_window: top}",
            "line 2: move_window must be one of left, right, up, down: top",
        ),
        *(
            (
                f"keys:\n  H: {{move_window: up, distance: {distance}}}",
                ("line 2: distance must be a whole number above 0 or to_edge: "
                f"{distance}"),
            )
            for distance in ("0", "-1", "1.5", "far")
        ),
        (
            "keys:\n  H: {snap_window: up}",
            "line 2: snap_window must be one of left, right, top, bottom, full: up",
        ),
        ("keys:\n  H: {activate_app: }", "line 2: activate_app is empty"),
        (
            "keys:\n  H: {activate_app: a, reverse: yes}",
            "line 2: reverse must be true or false: yes",
        ),
        ("keys:\n  H: {activate_app: a, launch: }", "line 2: launch is empty"),
        # show
        (
            "keys:\n  H: {show: clipboard}",
            ("line 2: show must be one of clipboard_history, snippets, clipboard_tools: "
            "clipboard"),
        ),
        ("keys:\n  H: {show: windows}", "line 2: windows can only be shown in a page"),
        ("keys:\n  H: {show: snippets}", "line 2: there are no snippets to show"),
        (
            HISTORY + "keys:\n  H: {show: {All: [clipboard_tools]}}",
            "line 3: there are no clipboard_tools to show",
        ),
        ("keys:\n  H: {show: {}}", "line 2: show has no pages"),
        ("keys:\n  H: {show: {All: []}}", "line 2: page All has no lists"),
        ("keys:\n  H: {show: {All: windows}}", "line 2: page All must be a list"),
        (
            "keys:\n  H: {show: {All: [window]}}",
            ("line 2: show must be one of clipboard_history, snippets, clipboard_tools, "
            "key_bindings, actions, applications, bookmarks, controls, windows, "
            "browser_tabs: window"),
        ),
        # then
        ("keys:\n  H: {then: {}}", "line 2: then has no keys"),
        ("keys:\n  H: {then: {A: Lefft}}", "line 2: unknown key: Lefft"),
        (
            "keys:\n  H: {then: {A: B, a: C}}",
            "line 2: a is already assigned on line 2",
        ),
        (
            "keys:\n  H:\n    then:\n      A: {then: {B: C}}",
            "line 4: then cannot be in another then",
        ),
        *(
            (
                (f"keys:\n  F1: {{then: {{{key}: A}}}}\n"
                "  Muhenkan: {hold: {layer: B}}\nlayers: {B: {keys: {C: D}}}"),
                f"line 2: {key} is held for other keys, so it cannot be in then",
            )
            for key in ("RCtrl", "LWin", "Shift-LAlt", "Muhenkan")
        ),
        ("keys:\n  H: {date: '%Q'}", "line 2: not a strftime format: %Q"),
        # tap and hold
        (
            "keys:\n  H: {tap: A}",
            "line 2: only Ctrl, Shift, Alt and Win can have a tap alone",
        ),
        ("keys:\n  H: {hold: {}}", "line 2: hold needs a layer"),
        ("keys:\n  H: {hold: A}", "line 2: hold must be a list of 'name: value'"),
        ("keys:\n  H: {hold: {layer: A}}", "line 2: unknown layer: A"),
        (
            "keys:\n  Ctrl-H: {hold: {layer: A}}\nlayers: {A: {keys: {B: C}}}",
            "line 2: a key with modifiers cannot hold a layer",
        ),
        (
            ("keys:\n  LWin: {hold: {layer: A}}\nlayers: {A: {keys: {B: C}}}\n"
            "replace: {LWin: F1}"),
            "line 2: LWin is already replaced on line 4",
        ),
        (
            "keys:\n  H: {tap: block, hold: {layer: A}}\nlayers: {A: {keys: {B: C}}}",
            "line 2: tap cannot be block; leave it out",
        ),
        (
            "keys: {H: {tap: {tap: A}, hold: {layer: A}}}\nlayers: {A: {keys: {B: C}}}",
            "line 1: unknown item in an action: tap",
        ),
        (
            "keys:\n" + "".join(f"  F{n}: {{hold: {{layer: A}}}}\n" for n in (1, 2, 3))
            + "layers: {A: {keys: {B: C}}}",
            "line 4: only 2 keys can hold a layer: A",
        ),
        # double_tap
        *(
            (text.format(value), f"line 2: {problem}")
            for text in (
                "keys:\n  H: {}",
                "layers: {{A: {{keys: {{\n  H: {}}}}}}}",
                "apps: [{{app: a, keys: {{\n  H: {}}}}}]",
            )
            for value, problem in (
                (
                    "{double_tap: A, hold: {layer: B}}",
                    "double_tap cannot be beside hold",
                ),
                ("{double_tap: block}", "double_tap cannot be block; leave it out"),
                (
                    "{tap: block, double_tap: A}",
                    "tap cannot be block; leave it out",
                ),
                ("{double_tap: }", "an action is empty"),
                ("{tap: Lefft, double_tap: A}", "unknown key: Lefft"),
                (
                    "{double_tap: A, triple_tap: B}",
                    "unknown item in tap and double_tap of H: triple_tap",
                ),
                (
                    "{double_tap: {double_tap: A}}",
                    "unknown item in an action: double_tap",
                ),
            )
        ),
        *(
            (
                text.format(key),
                (f"line 2: {key} is held for other keys, "
                "so it cannot have a double_tap"),
            )
            for text in (
                "layers: {{A: {{keys: {{\n  {}: {{double_tap: B}}}}}}}}",
                "apps: [{{app: a, keys: {{\n  {}: {{double_tap: B}}}}}}]",
            )
            for key in (
                *(f"{side}{name}" for side in "LR"
                for name in ("Ctrl", "Shift", "Alt", "Win")),
                "Shift-LCtrl",
            )
        ),
        (
            "keys:\n  RCtrl: {tap: A, double_tap: B}",
            "line 2: RCtrl is held for other keys, so it cannot have a double_tap",
        ),
        *(
            (
                f"{text}\nkeys: {{Muhenkan: {{hold: {{layer: A}}}}}}",
                ("line 2: Muhenkan is held for other keys, "
                "so it cannot have a double_tap"),
            )
            for text in (
                "layers: {A: {keys: {\n  Muhenkan: {double_tap: B}}}}",
                "layers: {A: {keys: {C: D}}, B: {keys:\n  {Muhenkan: {double_tap: B}}}}",
                ("apps: [{app: a, keys: {\n  Muhenkan: {double_tap: B}}}]\n"
                "layers: {A: {keys: {C: D}}}"),
            )
        ),
        (
            "keys:\n  H: {then: {A: {double_tap: B}}}",
            "line 2: double_tap cannot be in then",
        ),
        # the tapping_term of a key
        *(
            (text.format(value), f"line 2: tapping_term {problem}: {value}")
            for text in (
                "keys:\n  RCtrl: {{tap: A, tapping_term: {}}}",
                ("keys:\n  H: {{tap: A, hold: {{layer: B}}, tapping_term: {}}}\n"
                "layers: {{B: {{keys: {{C: D}}}}}}"),
                "apps: [{{app: a, keys: {{\n  RCtrl: {{tap: A, tapping_term: {}}}}}}}]",
                "keys:\n  H: {{double_tap: A, tapping_term: {}}}",
                "keys:\n  H: {{tap: B, double_tap: A, tapping_term: {}}}",
                "layers: {{A: {{keys: {{\n  H: {{double_tap: B, tapping_term: {}}}}}}}}}",
                "apps: [{{app: a, keys: {{\n  H: {{double_tap: B, tapping_term: {}}}}}}}]",
            )
            for value, problem in (
                *((value, "must be a whole number above 0")
                for value in ("0", "-1", "1.5", "fast")),
                ("10001", "must be 10000 or less"),
            )
        ),
        *(
            (
                text.format(value),
                f"line 2: tapping_term must be a whole number above 0: {shown}",
            )
            for text in (
                "keys:\n  RCtrl: {{tap: A, tapping_term: {}}}",
                "keys:\n  H: {{double_tap: A, tapping_term: {}}}",
            )
            for value, shown in (
                ("", "(empty)"),
                ("''", "(empty)"),
                ("[300]", "(not a single value)"),
                ("{A: 300}", "(not a single value)"),
            )
        ),
        *(
            (
                (f"keys:\n  Muhenkan: {{hold: {{layer: A}}, tapping_term: {term}}}\n"
                "layers: {A: {keys: {B: C}}}"),
                "line 2: tapping_term of Muhenkan needs a tap",
            )
            for term in (150, 0)
        ),
        *(
            (f"keys:\n  {key}: {{{items}}}", f"line 2: {problem}")
            for key in ("H", "RCtrl")
            for items, problem in (
                ("tapping_term: 300", "unknown item in an action: tapping_term"),
                (
                    "text: a, tapping_term: 300",
                    "unknown item in an action: tapping_term",
                ),
            )
        ),
        # hold: {immediately: ...}
        *(
            (
                (f"keys:\n  H: {{tap: A, hold: {{layer: B, immediately: {value}}}}}\n"
                "layers: {B: {keys: {C: D}}}"),
                f"line 2: immediately must be true or false: {value}",
            )
            for value in ("yes", "on", "True", "1")
        ),
        (
            ("keys:\n  H: {tap: A, hold: {layer: B, immediately: }}\n"
            "layers: {B: {keys: {C: D}}}"),
            "line 2: immediately is empty",
        ),
        *(
            (
                (f"keys:\n  Henkan: {{hold: {{layer: A, immediately: {value}}}}}\n"
                "layers: {A: {keys: {B: C}}}"),
                "line 2: immediately of Henkan needs a tap",
            )
            for value in ("true", "false")
        ),
        (
            "keys:\n  H: {tap: A, hold: {immediately: true}}",
            "line 2: hold needs a layer",
        ),
        (
            ("keys:\n  H: {tap: A, hold: {layer: B}, immediately: true}\n"
            "layers: {B: {keys: {C: D}}}"),
            "line 2: unknown item in tap and hold of H: immediately",
        ),
        # hold_immediately, the name up to 0.0.7
        *(
            (
                (f"keys:\n  H: {{{items}, hold_immediately: {value}}}\n"
                "layers: {B: {keys: {C: D}}}"),
                ("line 2: hold_immediately has moved into "
                f"hold: {{layer: ..., immediately: {value}}}"),
            )
            for items in ("tap: A, hold: {layer: B}", "hold: {layer: B}")
            for value in ("true", "false")
        ),
        # layers
        ("layers:\n  A:", "line 2: layer A is empty"),
        ("layers:\n  A: {}", "line 2: layer A has no keys"),
        ("layers:\n  A: {unlisted: block}", "line 2: layer A has no keys"),
        (
            "layers:\n  A: {unlisted: stop, keys: {B: C}}",
            "line 2: unlisted must be block or pass: stop",
        ),
        (
            "layers:\n  A: {keys: {B: C}}\n  A: {keys: {B: C}}",
            "line 3: A is already written on line 2",
        ),
        (
            "layers:\n" + "".join(f"  L{n}: {{keys: {{B: C}}}}\n" for n in range(5)),
            "line 6: only 4 layers can be defined",
        ),
        (
            "layers:\n  A:\n    keys:\n      B: {hold: {layer: A}}",
            "line 4: tap and hold cannot be in a layer",
        ),
        (
            "layers:\n  A:\n    keys:\n      B: {tap: C}",
            "line 4: tap and hold cannot be in a layer",
        ),
        (
            HOLDS + "layers:\n  A:\n    keys:\n      Muhenkan: B",
            "line 6: Muhenkan is the only key that holds layer A",
        ),
        # replace
        ("replace:\n  RAlt: Appps", "line 2: unknown key: Appps"),
        ("replace:\n  RAlt: {text: a}", "line 2: a key to replace with must be a single value"),
        (
            "replace:\n  Ctrl-A: B",
            "line 2: only a key without modifiers can be replaced",
        ),
        ("replace:\n  A: Ctrl-B", "line 2: a key can only be replaced with one key"),
        # snippets and clipboard_tools
        ("snippets: {text: a}", "line 1: snippets must be a list"),
        ("snippets:\n  - {label: a}", "line 2: a snippet needs either a text or a date"),
        (
            "snippets:\n  - {text: a, date: '%d'}",
            "line 2: a snippet needs either a text or a date",
        ),
        ("snippets:\n  - {date: '%Q'}", "line 2: not a strftime format: %Q"),
        ("snippets:\n  - {txt: a, text: b}", "line 2: unknown item in a snippet: txt"),
        ("clipboard_tools:\n  - lower", "line 2: unknown clipboard tool: lower"),
        # apps
        ("apps: {app: a}", "line 1: apps must be a list"),
        (
            "apps:\n  - {keys: {A: B}}",
            "line 2: an item of apps needs one of app, title, class_name, focus_path",
        ),
        ("apps:\n  - {app: a}", "line 2: an item of apps needs keys or layers"),
        ("apps:\n  - {app: , keys: {A: B}}", "line 2: app is empty"),
        (
            "apps:\n  - app: a\n    layers: {Mane: {keys: {A: B}}}",
            "line 3: unknown layer: Mane",
        ),
        (
            "apps:\n  - app: a\n    layers: {A: {}}\nlayers: {A: {keys: {B: C}}}",
            "line 3: layer A of apps has no keys",
        ),
        (
            ("apps:\n  - app: a\n    layers: {A: {unlisted: block, keys: {B: C}}}\n"
            "layers: {A: {keys: {B: C}}}"),
            "line 3: unknown item in layer A of apps: unlisted",
        ),
        (
            ("apps:\n  - app: a\n    keys: {F1: {hold: {layer: A}}}\n"
            "layers: {A: {keys: {B: C}}}"),
            "line 3: hold can only be in the top-level keys",
        ),
        (
            HOLDS + "layers: {A: {keys: {B: C}}}\n"
            "apps:\n  - app: a\n    layers: {A: {keys: {Muhenkan: B}}}",
            "line 6: Muhenkan is the only key that holds layer A",
        ),
        # clipboard_history
        (
            "clipboard_history: {persist: off}",
            "line 1: persist must be true or false: off",
        ),
        *(
            (
                f"clipboard_history: {{max_items: {count}}}",
                f"line 1: max_items must be a whole number, 0 or above: {count}",
            )
            for count in ("-1", "1.5", "many")
        ),
        (
            "clipboard_history: {max_data_size: 0}",
            "line 1: max_data_size must be a whole number above 0: 0",
        ),
        (
            "clipboard_history: {max_data_size: 10MB}",
            "line 1: max_data_size must be a whole number above 0: 10MB",
        ),
        ("clipboard_history: {max_items: }", "line 1: max_items is empty"),
        (
            "clipboard_history: {size: 1}",
            "line 1: unknown item in clipboard_history: size",
        ),
        (  # not also that the history is off: it would not be, without the mistake
            "clipboard_history: {max_item: 500}\nkeys: {H: {show: clipboard_history}}",
            "line 1: unknown item in clipboard_history: max_item",
        ),
        # settings
        *(
            (
                f"settings:\n  tapping_term: {term}",
                f"line 2: tapping_term must be a whole number above 0: {term}",
            )
            for term in ("0", "-1", "1.5", "fast")
        ),
        (
            "settings:\n  tapping_term: 10001",
            "line 2: tapping_term must be 10000 or less: 10001",
        ),
        ("settings:\n  tapping_term:", "line 2: tapping_term is empty"),
        (
            "settings:\n  pass_to_remote_desktop: off",
            "line 2: pass_to_remote_desktop must be true or false: off",
        ),
        (
            "settings:\n  pass_to_remote_desktop:",
            "line 2: pass_to_remote_desktop is empty",
        ),
        ("settings:\n  tap: 1", "line 2: unknown item in settings: tap"),
        *(
            (f"settings:\n  key_sequence: {{\n    {written}}}", f"line 3: {problem}")
            for written, problem in (
                (
                    "delay_between_keys: -1",
                    "delay_between_keys must be a whole number, 0 or above: -1",
                ),
                (
                    "delay_between_keys: fast",
                    "delay_between_keys must be a whole number, 0 or above: fast",
                ),
                (
                    "delay_between_keys: 1001",
                    "delay_between_keys must be 1000 or less: 1001",
                ),
                (
                    "repeat_while_held: once",
                    "repeat_while_held must be true or false: once",
                ),
                ("delay: 1", "unknown item in key_sequence: delay"),
            )
        ),
        ("settings:\n  key_sequence:", "line 2: key_sequence is empty"),
        # wait
        *(
            (text.format("{wait: 30}"), "line 2: wait can only be in a list")
            for text in (
                "keys:\n  H: {}",
                "keys: {{\n  RCtrl: {{tap: {}}}}}",
                "keys: {{\n  H: {{double_tap: {}}}}}",
                "keys: {{\n  H: {{tap: {}, double_tap: A}}}}",
                "keys: {{H: {{then: {{\n  A: {}}}}}}}",
            )
        ),
        ("keys:\n  H: [{wait: 30}]", "line 2: the list only waits"),
        ("keys:\n  H: [{wait: 0}, {wait: 30}]", "line 2: the list only waits"),
        *(
            (
                f"keys:\n  H: [A,\n    {{wait: {wait}}}]",
                f"line 3: wait must be a whole number, 0 or above: {wait}",
            )
            for wait in ("-1", "fast", "1.5")
        ),
        ("keys:\n  H: [A, {wait: 10001}]", "line 2: wait must be 10000 or less: 10001"),
        ("keys:\n  H: [A, {wait: }]", "line 2: wait is empty"),
        # the length of text
        *(
            (
                f"keys:\n  H: {action}",
                (
                    "line 2: text must be 300 characters or less, "
                    f"put a longer one in snippets: {length}"
                ),
            )
            for action, length in (
                (f"{{text: {'a' * 301}}}", 301),
                (f"{{text: {'😀' * 151}}}", 302),
                (f"[A, {{text: {'a' * 301}}}]", 301),
                # not the total as well
                (f"[{{text: {'a' * 301}}}, {{text: {'b' * 300}}}]", 301),
            )
        ),
        *(
            (
                (
                    f"{settings}keys: {{H: [{{text: {'a' * 200}}}, {{wait: 500}}, "
                    f"{{text: {'b' * more}}}]}}"
                ),
                (
                    f"line {line}: the texts of a list must be 300 characters or less "
                    f"in total: {200 + more}"
                ),
            )
            for settings, line in (
                ("", 1),
                ("settings: {key_sequence: {delay_between_keys: 0}}\n", 2),
            )
            for more in (101, 200)
        ),
    ],
)
def test_a_mistake_is_told_with_its_line(
    complaints: Callable[[str | bytes], list[str]], content: str | bytes, problem: str
) -> None:
    """Each mistake alone, and nothing else is told with it."""
    assert complaints(content) == [problem]


@pytest.mark.parametrize("history", ["", "clipboard_history: {max_items: 0}"])
@pytest.mark.parametrize("shown", ["clipboard_history", "clipboard_tools"])
@pytest.mark.parametrize(
    "action",
    [
        "{{show: {}}}",
        "{{show: {{All: [windows, {}]}}}}",
        "{{double_tap: {{show: {}}}}}",
    ],
)
def test_a_list_that_needs_the_history_cannot_be_shown_while_it_is_off(
    complaints: Callable[[str | bytes], list[str]],
    history: str,
    shown: str,
    action: str,
) -> None:
    """Alone, in a page, and with a double tap. It would always be empty."""
    text = f"clipboard_tools: [quote]\n{history}\nkeys:\n  H: {action.format(shown)}"
    assert complaints(text) == [f"line 4: {shown} {OFF}"]


def test_an_empty_list_that_needs_the_history_has_two_mistakes(
    complaints: Callable[[str | bytes], list[str]],
) -> None:
    """Turning the history on would not be enough."""
    assert complaints("keys: {H: {show: clipboard_tools}}") == [
        f"line 1: clipboard_tools {OFF}",
        "line 1: there are no clipboard_tools to show",
    ]


def test_every_mistake_is_told_in_the_order_of_the_file(
    complaints: Callable[[str | bytes], list[str]],
) -> None:
    """The user corrects them in one go. A wrong key does not hide its action."""
    text = """
clipboard_history: {persist: maybe}
layers:
  Move:
    unlisted: blok
    keys:
      H: Lefft
      Enter: A
      Return: B
keys:
  Muhenkann: {txt: a}
  Henkann: {tap: Kanna, hold: {layer: Mov}}
  Henkan: {tap: Kanna, hold: {layer: Mov}}
"""
    assert complaints(text) == [
        "line 2: persist must be true or false: maybe",
        "line 5: unlisted must be block or pass: blok",
        "line 7: unknown key: Lefft",
        "line 9: Return is already assigned on line 8",
        "line 11: unknown item in an action: txt",
        "line 11: unknown key: Muhenkann",
        "line 12: unknown key: Henkann",
        "line 12: unknown key: Kanna",
        "line 12: unknown layer: Mov",
        "line 13: unknown key: Kanna",
        "line 13: unknown layer: Mov",
    ]


def test_mistakes_in_both_settings_are_told(
    complaints: Callable[[str | bytes], list[str]],
) -> None:
    """The first one does not hide the second."""
    text = "settings:\n  tapping_term: 0\n  pass_to_remote_desktop: off"
    assert complaints(text) == [
        "line 2: tapping_term must be a whole number above 0: 0",
        "line 3: pass_to_remote_desktop must be true or false: off",
    ]


@pytest.mark.parametrize(
    ("text", "term", "passes"),
    [
        ("", 200, True),
        ("settings: {}", 200, True),
        ("settings: {pass_to_remote_desktop: true}", 200, True),
        ("settings: {pass_to_remote_desktop: false}", 200, False),
        ("settings: {tapping_term: 300}", 300, True),
        ("settings: {tapping_term: 300, pass_to_remote_desktop: false}", 300, False),
    ],
)
def test_each_setting_is_read_without_the_other(
    tmp_path: Path, text: str, term: int, passes: bool
) -> None:
    """One that is left out has its default."""
    path = tmp_path / "keymap.yml"
    path.write_text(text, encoding="utf-8")
    read = read_keymap_file(path)
    assert (read.tapping_term, read.pass_to_remote_desktop) == (term, passes)


@pytest.mark.parametrize("term", [1, 10000])
def test_the_time_of_a_key_has_the_limits_of_the_setting(
    tmp_path: Path, term: int
) -> None:
    """The shortest and the longest are read, for one tap and for two."""
    path = tmp_path / "keymap.yml"
    path.write_text(
        f"keys: {{RCtrl: {{tap: A, tapping_term: {term}}}, "
        f"H: {{double_tap: A, tapping_term: {term}}}}}",
        encoding="utf-8",
    )
    read = read_keymap_file(path)
    (tap,), (double_tap,) = read.taps, read.assignments
    assert tap.tapping_term == term
    assert isinstance(double_tap.action, DoubleTap)
    assert double_tap.action.tapping_term == term
    assert read.tapping_term == 200


@pytest.mark.parametrize(
    ("item", "waiting"),
    [
        ("", ["Space", "RAlt"]),
        (", immediately: false", ["Space", "RAlt"]),
        (", immediately: true", ["RAlt"]),
    ],
)
def test_a_key_that_holds_a_layer_waits_unless_told_not_to(
    tmp_path: Path, item: str, waiting: list[str]
) -> None:
    """One without a tap can have one in ``apps``."""
    path = tmp_path / "keymap.yml"
    path.write_text(
        f"keys: {{Space: {{tap: Space, hold: {{layer: L{item}}}}}, "
        "RAlt: {hold: {layer: L}}, RCtrl: {tap: F1}}\n"
        "layers: {L: {keys: {H: Left}}}",
        encoding="utf-8",
    )
    assert read_keymap_file(path).waiting_keys == waiting


def test_one_mistake_keeps_all_of_the_file_from_taking_effect(tmp_path: Path) -> None:
    """Also the settings that are right."""
    path = tmp_path / "keymap.yml"
    path.write_text("", encoding="utf-8")
    board = Keyboard(path)
    history = ClipboardHistory(None, str(tmp_path / "clipboard.json"))
    board.keymap._clipboard_history = history
    assert not board.reload("clipboard_history: {persist: false}\nkeys: {A: B, C: Dd}")
    assert history.persist
    assert board.tap("A") == ["A"]


@pytest.mark.parametrize(
    ("text", "delay", "repeats"),
    [
        ("", 30, True),
        ("settings: {}", 30, True),
        ("settings: {key_sequence: {}}", 30, True),
        ("settings: {key_sequence: {delay_between_keys: 0}}", 0, True),
        ("settings: {key_sequence: {delay_between_keys: 1000}}", 1000, True),
        ("settings: {key_sequence: {repeat_while_held: true}}", 30, True),
        ("settings: {key_sequence: {repeat_while_held: false}}", 30, False),
        (
            "settings: {key_sequence: {delay_between_keys: 5, repeat_while_held: false}}",
            5,
            False,
        ),
    ],
)
def test_each_setting_of_the_lists_is_read_without_the_other(
    tmp_path: Path, text: str, delay: int, repeats: bool
) -> None:
    """One that is left out has its default."""
    path = tmp_path / "keymap.yml"
    path.write_text(text, encoding="utf-8")
    read = read_keymap_file(path)
    assert (read.delay_between_keys, read.repeat_while_held) == (delay, repeats)


_TWO = f"[{{text: {'a' * 150}}}, {{text: {'b' * 150}}}]"


@pytest.mark.parametrize(
    "text",
    [
        "keys: {H: [A, {wait: 0}]}",
        "keys: {H: [{wait: 10000}, A]}",
        f"keys: {{H: {{text: {'a' * 300}}}}}",
        f"keys: {{H: {{text: {'😀' * 150}}}}}",
        f"keys: {{H: {_TWO}}}",
        f"settings: {{key_sequence: {{delay_between_keys: 0}}}}\nkeys: {{H: {_TWO}}}",
        # each is an action of its own
        f"keys: {{H: {{tap: {_TWO}, double_tap: {_TWO}}}, J: {_TWO}}}",
        f"keys: {{H: {{then: {{A: {_TWO}, B: {_TWO}}}}}}}",
        # not counted
        f"keys: {{H: [{{text: {'a' * 300}}}, {{date: '{'-' * 300}'}}, A]}}",
        f"keys: {{H: {{balloon: {'a' * 301}}}}}",
        f"snippets: [{{text: {'a' * 301}}}]",
    ],
)
def test_waits_and_texts_up_to_the_limit_are_right(tmp_path: Path, text: str) -> None:
    """At the limit, and where there is none."""
    path = tmp_path / "keymap.yml"
    path.write_text(text, encoding="utf-8")
    read_keymap_file(path)
