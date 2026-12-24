"""Turns the actions of a key assignment file into values of the engine's key tables."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from keyhac import actions as keyhac_actions
from keyhac.core import sources
from keyhac.core.action import PlaybackRecordedKeys, ToggleRecordingKeys
from keyhac.core.candidate import Candidate
from keyhac.core.source import CandidateSource, ChooserPage
from keyrein.blocked_keys import blocking
from keyrein.double_tap import TapKey
from keyrein.key_sequence import Send
from keyrein.keymap_actions import (
    TOGGLE_IME,
    Action,
    ActivateApp,
    ActivateWindow,
    Balloon,
    Block,
    Command,
    DoubleTap,
    Keystroke,
    MoveWindow,
    Show,
    ShowPages,
    SnapWindow,
    Steps,
    Text,
    Then,
)
from keyrein.keymap_file import KeymapFile, Snippet
from keyrein.toggle_ime import ToggleIme

if TYPE_CHECKING:
    from keyhac.core.keymap import Keymap

_TOOL_ICON = "🔄"
_TOOLS: dict[str, tuple[str, Callable[[str], str]]] = {
    "quote": ("Quote", keyhac_actions.ShowClipboardTools.quote),
    "unindent": ("Unindent", keyhac_actions.ShowClipboardTools.unindent),
    "upper_case": ("Upper case", str.upper),
    "half_width": ("Half width", keyhac_actions.ShowClipboardTools.to_half_width),
    "full_width": ("Full width", keyhac_actions.ShowClipboardTools.to_full_width),
}

#: Further than any screen is wide: the window stops at an edge before.
_FAR = 9999
_BALLOON_SECONDS = 2.0

_WindowAction = MoveWindow | SnapWindow | ActivateWindow | ActivateApp
#: The other actions that take a function.
_More = Command | Show | ShowPages | Balloon | _WindowAction


class ActionFactory:
    """Makes the values of the key tables of one key assignment file."""

    def __init__(
        self,
        keymap: "Keymap",
        file: KeymapFile,
        key_of: Callable[[str], tuple[str, int]],
    ) -> None:
        """Keep what the actions have in common.

        Args:
            keymap: The engine that will run the actions.
            file: The file, for its settings and lists.
            key_of: Gives the expression and the code of a key as the engine sees it.
        """
        self._key_of = key_of
        self._tapping_term = file.tapping_term
        self._delay_between_keys = file.delay_between_keys
        self._repeat_while_held = file.repeat_while_held
        self._keymap = keymap
        self._snippets = [_snippet(snippet) for snippet in file.snippets]
        self._tools = [(_TOOL_ICON, *_TOOLS[name]) for name in file.tools]

    def make(self, action: Action, code: int, name: str) -> object:
        """Make the value for one key.

        Args:
            action: What the key does.
            code: The virtual key code of the key.
            name: What to call the key while a second one is awaited.

        Returns:
            A key expression, a function, or a key table for the second key.
        """
        if isinstance(action, Keystroke):
            return action.key
        if isinstance(action, Block):
            return blocking(self._keymap, code)
        if isinstance(action, Steps):
            return self._send(action, code, repeats=self._repeat_while_held)
        if isinstance(action, Then):
            return self._second_keys(action, name)
        if isinstance(action, DoubleTap):
            tap = None if action.tap is None else self.make(action.tap, code, name)
            double_tap = self.make(action.double_tap, code, name)
            return TapKey(self._keymap, code, tap, double_tap, self._tapping_term)
        if action == Command(TOGGLE_IME):
            return ToggleIme(self._keymap, code)
        return self._callable(action)

    def _second_keys(self, action: Then, name: str) -> object:
        """Make the key table for the second key.

        Args:
            action: The second keys, and what they do.
            name: What the balloon shows meanwhile.

        Returns:
            The table.
        """
        table = self._keymap.define_keytable(name=name)
        for assignment in action.assignments:
            key, code = self._key_of(assignment.key)
            second = assignment.action
            table[key] = (
                # The table is not in effect any more when the key is repeated.
                self._send(second, code, repeats=False)
                if isinstance(second, Steps)
                else self.make(second, code, assignment.key)
            )
        return table

    def _send(self, action: Steps, code: int, *, repeats: bool) -> Send:
        """Make the function that sends keys and text.

        Args:
            action: What to send.
            code: The virtual key code of the key.
            repeats: Whether to send a list again while the key is held.

        Returns:
            The function.
        """
        delay = self._delay_between_keys
        return Send(self._keymap, action.steps, code, delay, repeats=repeats)

    def _callable(self, action: _More) -> Callable[[], object]:
        """Make the function for an action that is more than a key.

        Args:
            action: The action.

        Returns:
            The function.
        """
        match action:
            case Command(name):
                return self._command(name)
            case Balloon(text):
                return ShowBalloon(self._keymap, text)
            case Show(name):
                return self._show(name)
            case ShowPages(pages):
                return self._show_pages(pages)
            case _:
                return _window_action(action)

    def _command(self, name: str) -> Callable[[], object]:
        """Make the function for an action that is one word.

        Args:
            name: The word.

        Returns:
            The function.
        """
        commands: dict[str, Callable[[], Callable[[], object]]] = {
            "minimize_window": lambda: MinimizeWindow(self._keymap),
            "record_macro": ToggleRecordingKeys,
            "play_macro": PlaybackRecordedKeys,
            "report_caret": keyhac_actions.ReportCaretAnchor,
        }
        return commands[name]()

    def _show(self, name: str) -> Callable[[], object]:
        """Make the function that opens one list.

        Args:
            name: The name of the list.

        Returns:
            The function.
        """
        if name == "snippets":
            return keyhac_actions.ShowClipboardSnippets(self._snippets)
        if name == "clipboard_tools":
            return keyhac_actions.ShowClipboardTools(self._tools)
        return keyhac_actions.ShowClipboardHistory()

    def _show_pages(
        self, pages: tuple[tuple[str, tuple[str, ...]], ...]
    ) -> Callable[[], object]:
        """Make the function that opens lists divided into pages.

        Args:
            pages: The name of each page, and the names of its lists.

        Returns:
            The function.
        """
        # One of each: the window reads a list again when it is another object.
        shown = {name: self._source(name) for _page, names in pages for name in names}
        return keyhac_actions.ShowCandidates(
            [ChooserPage(page, [shown[name] for name in names]) for page, names in pages]
        )

    def _source(self, name: str) -> CandidateSource:
        """Make a list to put in a page.

        Args:
            name: The name of the list.

        Returns:
            The list.
        """
        makers: dict[str, Callable[[], CandidateSource]] = {
            "clipboard_history": sources.ClipboardHistorySource,
            "snippets": lambda: sources.SnippetsSource(self._snippets),
            "clipboard_tools": lambda: sources.ClipboardToolsSource(self._tools),
            "key_bindings": sources.KeyBindingsSource,
            "actions": sources.ActionsSource,
            "applications": sources.ApplicationsSource,
            "bookmarks": sources.BrowserBookmarksSource,
            "controls": sources.WindowControlsSource,
            "windows": lambda: OpenWindows(self._keymap),
            "browser_tabs": sources.BrowserTabsSource,
        }
        return makers[name]()


def _window_action(action: _WindowAction) -> Callable[[], object]:
    """Make the function for an action on a window.

    Args:
        action: The action.

    Returns:
        The function.
    """
    match action:
        case SnapWindow(position):
            return keyhac_actions.SnapWindow(position)
        case ActivateWindow(app):
            return keyhac_actions.ActivateWindow(app=app)
        case ActivateApp(app, launch, reverse):
            application = keyhac_actions.ActivateApplication(app, reverse=reverse)
            if launch is not None:
                application.launch = launch
            return application
        case MoveWindow(direction, distance):
            return keyhac_actions.MoveWindow(
                direction=direction,
                distance=_FAR if distance is None else distance,
                window_edge=distance is None,
            )


def _snippet(snippet: Snippet) -> tuple[str, str, object]:
    """Turn a snippet into what Keyhac's list of them takes.

    Args:
        snippet: The snippet.

    Returns:
        The icon, the label, and the text or what gives it.
    """
    content = snippet.content
    value = (
        content.text
        if isinstance(content, Text)
        else keyhac_actions.DateTimeSnippet(content.format)
    )
    return snippet.icon, snippet.label, value


class MinimizeWindow:
    """Minimizes the window in front."""

    def __init__(self, keymap: "Keymap") -> None:
        """Keep the engine.

        Args:
            keymap: What knows the windows.
        """
        self._keymap = keymap

    def __repr__(self) -> str:
        """Describe it for the log and the list of key bindings.

        Returns:
            Its name.
        """
        return "MinimizeWindow()"

    def __call__(self) -> None:
        """Minimize it, when there is one, without waiting for the application."""
        window = self._keymap.get_active_window()
        if window is not None:
            window.request_minimize()


class ShowBalloon:
    """Shows text near the text cursor for a moment."""

    def __init__(self, keymap: "Keymap", text: str) -> None:
        """Keep the text.

        Args:
            keymap: What shows it.
            text: The text.
        """
        self._keymap = keymap
        self._text = text

    def __repr__(self) -> str:
        """Describe it for the log and the list of key bindings.

        Returns:
            Its name and the text.
        """
        return f"ShowBalloon({self._text!r})"

    def __call__(self) -> None:
        """Show it. There are no balloons under ``--no-ui``."""
        pop = getattr(self._keymap, "pop_balloon", None)
        if pop is not None:
            pop("keyrein", self._text, _BALLOON_SECONDS)


class OpenWindows(CandidateSource):
    """The windows that are open, to go to one."""

    name = "Window"

    def __init__(self, keymap: "Keymap") -> None:
        """Keep the engine.

        Args:
            keymap: What knows the windows.
        """
        self._keymap = keymap

    def candidates(self) -> list[Candidate]:
        """List them.

        Returns:
            Those with a title, the one in front first.
        """
        return [
            Candidate(
                icon="🪟", display=f"{window.app_name} — {window.title}", payload=window
            )
            for window in self._keymap.list_windows()
            if window.title
        ]

    def on_chosen(self, candidate: Candidate, modifier_flags: int) -> None:  # noqa: ARG002 - the signature of Keyhac
        """Bring the chosen one to the front.

        Args:
            candidate: Its row.
            modifier_flags: The modifiers held meanwhile.
        """
        candidate.payload.activate()
