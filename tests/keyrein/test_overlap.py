"""Which assignment works when several are for the same press."""

from itertools import permutations, product

import pytest

from desktop_io.const import (
    MODKEY_CTRL_L,
    MODKEY_CTRL_R,
    MODKEY_SHIFT_L,
    MODKEY_SHIFT_R,
)
from desktop_io.key import KeyCondition
from desktop_io.vk import init_key_names
from keyrein.key_expressions import parse_key
from keyrein.overlap import UNASSIGNED, put_over

CTRL = ("", "Ctrl-", "LCtrl-", "RCtrl-", "LCtrl-RCtrl-", "Ctrl-LCtrl-")
KEYS = [ctrl + shift + "K" for ctrl, shift in product(CTRL, ("", "Shift-", "LShift-"))]
#: Every way of holding the modifiers.
HELD = [
    ctrl | shift
    for ctrl in (0, MODKEY_CTRL_L, MODKEY_CTRL_R, MODKEY_CTRL_L | MODKEY_CTRL_R)
    for shift in (0, MODKEY_SHIFT_L, MODKEY_SHIFT_R, MODKEY_SHIFT_L | MODKEY_SHIFT_R)
]


@pytest.fixture(autouse=True)
def key_names() -> None:
    """Set up the names of the keys, as the engine does when it starts."""
    init_key_names("windows", "jis")


def _presses() -> list[KeyCondition]:
    """List K with every way of holding the modifiers."""
    return [KeyCondition(parse_key("K").vk, held) for held in HELD]


def _merged(keys: tuple[str, ...]) -> dict[KeyCondition, object]:
    """Lay tables with one key each over one another, the last one on top."""
    merged: dict[KeyCondition, object] = {}
    for key in keys:
        put_over(merged, {parse_key(key): key})
    return merged


@pytest.mark.parametrize("count", [1, 2, 3])
def test_the_strongest_of_those_that_match_the_press_works(count: int) -> None:
    """For any tables, and any side held. Looked up one by one, it is the last."""
    presses = _presses()
    for keys in permutations(KEYS, count):
        merged = _merged(keys)
        for press in presses:
            matching = [key for key in keys if parse_key(key) == press]
            assert merged.get(press) == (matching[-1] if matching else None), keys


def test_no_two_assignments_are_left_for_one_press() -> None:
    """Else which one works would depend on the order of the table."""
    presses = _presses()
    for keys in permutations(KEYS, 3):
        merged = _merged(keys)
        assert all(sum(key == press for key in merged) <= 1 for press in presses), keys


def test_a_press_can_be_taken_away() -> None:
    """Only on the side that is meant."""
    merged = _merged(("Ctrl-K",))
    put_over(merged, {parse_key("LCtrl-K"): UNASSIGNED})
    assert [str(key) for key in merged] == ["D-RCtrl-K", "D-LCtrl-RCtrl-K"]


def test_a_tap_and_a_press_are_not_the_same() -> None:
    """The engine looks for them one after the other."""
    code = parse_key("RCtrl").vk
    merged: dict[KeyCondition, object] = {KeyCondition(code, oneshot=True): "tap"}
    put_over(merged, {KeyCondition(code): "press"})
    assert [*merged.values()] == ["tap", "press"]
