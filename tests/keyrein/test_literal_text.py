"""Text with a hyphen goes past an IME that is on, and leaves it on."""

import datetime
from collections.abc import Callable

import pytest

from keyhac.platform.fake import FakeImeProvider
from keyrein import key_sequence
from tests.keyrein.conftest import Desktop, FakeWindow, Hands, Keyboard

Start = Callable[[str], Keyboard]
Play = Callable[[str, str], list[str]]

HYPHEN = "keys: {H: {text: a-b}}"
#: What the application gets for it.
PLAIN = ["'a-b'"]
PAST_IME = ["Eisu", "'a-b'", "Kana"]


class _Ime(FakeImeProvider):
    """An IME that counts how often it is asked for its state.

    Attributes:
        asked: How often.
    """

    asked = 0

    def get_status(self) -> bool | None:
        """Count, and tell the state."""
        self.asked += 1
        return super().get_status()


@pytest.fixture
def ime() -> _Ime:
    """Provide an IME that is on.

    Returns:
        The IME.
    """
    return _Ime(True)


@pytest.fixture
def play(keyboard: Start, hands: Hands, ime: _Ime) -> Play:
    """Provide a function that loads a file and plays keys to a window with the IME.

    Returns:
        Takes the file and the script, and gives what the application got.
    """

    def start(text: str, script: str) -> list[str]:
        """Load the file, and play the script."""
        hands.board = keyboard(text)
        hands.board.keymap.ime_provider = ime
        return hands.play(script)

    return start


# -- when the IME is turned off for the text ----------------------------------


@pytest.mark.parametrize("text", ["-", "a-b", "--", "日本-語"])
def test_text_with_a_hyphen_goes_past_the_ime(play: Play, text: str) -> None:
    """All of it, between the keys that turn the IME off and on again."""
    received = play(f"keys: {{H: {{text: '{text}'}}}}", "+H -H")
    assert received == ["Eisu", repr(text), "Kana"]


def test_a_date_with_hyphens_goes_past_the_ime(
    play: Play, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What counts is the date, not the format: %F has no hyphen."""
    now = datetime.datetime(2026, 12, 29)
    monkeypatch.setattr(key_sequence, "_now", lambda: now)
    received = play("keys: {H: {date: '%F'}}", "+H -H")
    assert received == ["Eisu", "'2026-12-29'", "Kana"]


@pytest.mark.parametrize("text", ["ab", "ー", "\N{FULLWIDTH HYPHEN-MINUS}"])
def test_text_without_a_hyphen_is_typed_without_asking(
    play: Play, ime: _Ime, text: str
) -> None:
    """The IME leaves it alone. Only the hyphen of ASCII is one."""
    assert play(f"keys: {{H: {{text: '{text}'}}}}", "+H -H") == [repr(text)]
    assert ime.asked == 0


@pytest.mark.parametrize("status", [False, None])
def test_an_ime_that_is_not_known_to_be_on_is_not_turned_on(
    play: Play, ime: _Ime, status: bool | None
) -> None:
    """None is that of an application that does not answer."""
    ime.status = status
    assert play(HYPHEN, "+H -H") == PLAIN


def test_without_an_ime_provider_the_text_is_typed(play: Play, hands: Hands) -> None:
    """Nothing can be asked then."""
    play(HYPHEN, "")
    hands.board.keymap.ime_provider = None
    assert hands.play("+H -H") == PLAIN


def test_a_list_of_keyrein_gets_the_text_alone(
    play: Play, hands: Hands, ime: _Ime
) -> None:
    """It would take the keys for the IME for keys of its own."""
    play(HYPHEN, "")
    keymap = hands.board.keymap
    keys: list[object] = []
    texts: list[str] = []
    keymap._push_modal_input(keys.append, on_text=texts.append)
    assert hands.play("+H -H") == []
    keymap._pop_modal_input()
    assert (keys, texts, ime.asked) == ([], ["a-b"], 0)


def test_held_modifiers_are_let_go_of_and_held_again(play: Play, hands: Hands) -> None:
    """The keys for the IME are sent without them, as the text is."""
    assert play("keys: {Ctrl-H: {text: a-b}}", "+LCtrl +H") == PAST_IME
    assert hands.board.held == {"LCtrl"}
    hands.play("-H -LCtrl")


# -- the state between the texts of one press ---------------------------------


@pytest.mark.parametrize(
    ("pause", "received"), [(199, PAST_IME), (200, PAST_IME), (201, PLAIN)]
)
def test_a_repeat_goes_by_the_state_known_for_a_while(
    play: Play, hands: Hands, ime: _Ime, pause: int, received: list[str]
) -> None:
    """The application can be in the middle of the keys sent before."""
    assert play(HYPHEN, "+H") == PAST_IME
    ime.status = False
    assert hands.play(f"{pause} +H") == received
    hands.play("-H")


def test_each_repeat_makes_the_state_known_for_longer(
    play: Play, hands: Hands, ime: _Ime
) -> None:
    """However long the key is held."""
    assert play(HYPHEN, "+H") == PAST_IME
    ime.status = False
    assert hands.play("150 +H " * 5) == PAST_IME * 5
    hands.play("-H")


def test_an_application_that_does_not_answer_is_not_asked_at_each_repeat(
    play: Play, ime: _Ime
) -> None:
    """Each time holds up the keyboard."""
    ime.status = None
    assert play(HYPHEN, "+H 33 +H 33 +H -H") == PLAIN * 3
    assert ime.asked == 1


def test_another_press_asks_anew(play: Play, hands: Hands, ime: _Ime) -> None:
    """The user can have switched the IME in between."""
    assert play(HYPHEN, "+H -H") == PAST_IME
    ime.status = False
    assert hands.play("10 +H -H") == PLAIN


def test_the_texts_of_a_list_go_by_one_state(
    play: Play, hands: Hands, ime: _Ime
) -> None:
    """The second one comes 30 ms after the first."""
    assert play("keys: {H: [{text: a-b}, {text: a-b}]}", "+H -H") == PAST_IME
    ime.status = False
    assert hands.play("30 30") == PAST_IME


def test_a_list_asks_again_after_a_long_wait(
    play: Play, hands: Hands, ime: _Ime
) -> None:
    """Another window can be in front by then."""
    text = "keys: {H: [{text: a-b}, {wait: 201}, {text: a-b}]}"
    assert play(text, "+H -H") == PAST_IME
    ime.status = False
    assert hands.play("201 30") == PLAIN


@pytest.mark.parametrize("first", ["{text: a-b}", "{ime: on}", "{ime: off}"])
@pytest.mark.parametrize(("status", "received"), [(True, PAST_IME), (False, PLAIN)])
def test_a_list_asks_again_in_another_window(
    play: Play,
    hands: Hands,
    ime: _Ime,
    first: str,
    status: bool,
    received: list[str],
) -> None:
    """The IME of that one has a state of its own."""
    play(f"keys: {{H: [{first}, {{text: a-b}}]}}", "")
    keymap = hands.board.keymap
    ime.status = not status
    keymap.window_provider = Desktop(FakeWindow("editor", "One"))
    hands.play("+H -H")
    ime.status = status
    keymap.window_provider = Desktop(FakeWindow("editor", "Two"))
    assert hands.play("30") == received


@pytest.mark.parametrize("delay", [0, 30])
@pytest.mark.parametrize(
    ("step", "status", "received"),
    [
        ("{ime: off}", True, ["Eisu", *PLAIN]),
        ("eisu", True, ["Eisu", *PLAIN]),
        ('" Eisu "', True, ["Eisu", *PLAIN]),
        ("(26)", True, ["Eisu", *PLAIN]),
        ("{ime: on}", False, ["Kana", *PAST_IME]),
    ],
)
def test_the_state_a_list_puts_the_ime_in_counts(
    play: Play, ime: _Ime, step: str, status: bool, received: list[str], delay: int
) -> None:
    """The IME still has the other one when the text is sent."""
    ime.status = status
    settings = f"settings: {{key_sequence: {{delay_between_keys: {delay}}}}}"
    text = f"{settings}\nkeys: {{H: [{step}, {{text: a-b}}]}}"
    assert play(text, "+H -H 30 30") == received


@pytest.mark.parametrize(
    ("action", "received"),
    [("{text: a-b}", PAST_IME), ("[{text: a-b}, B]", [*PAST_IME, "B"])],
)
def test_a_macro_goes_past_the_ime(
    play: Play, hands: Hands, action: str, received: list[str]
) -> None:
    """A list is sent at once then."""
    text = f"keys: {{H: {action}, R: record_macro, P: play_macro}}"
    assert play(text, "+R -R +H -H 30 30 +R -R") == received
    assert hands.play("+P -P") == received
