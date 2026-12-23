"""Reads the keys written in a key assignment file, such as ``Ctrl-Shift-A``.

They are Keyhac's key expressions without what only its engine or macOS uses:
the prefixes ``O-``, ``D-`` and ``U-`` and the modifiers ``User0`` to ``User3``,
``Cmd`` and ``Fn``.
"""

import re
from itertools import product

from desktop_io.const import (
    MODKEY_ALT,
    MODKEY_CTRL,
    MODKEY_PLANE_BITS,
    MODKEY_PLANE_MASK,
    MODKEY_SHIFT,
    MODKEY_WIN,
)
from desktop_io.key import KeyCondition
from desktop_io.vk import STR_MOD_TABLE, get_key_names

_RAW_CODE = re.compile(r"\((\d{1,3})\)")
# Windows documents 1 to 254; tools that inject keys use 255 too.
_MAX_CODE = 255


def _on_either_side(modifier: int) -> int:
    """Widen a modifier to its left and right keys.

    Args:
        modifier: The bit that stands for either side.

    Returns:
        That bit, the left one, and the right one.
    """
    return (
        modifier | modifier << MODKEY_PLANE_BITS | modifier << (MODKEY_PLANE_BITS * 2)
    )


#: The modifiers an application sees, by the name that means either side.
MODIFIERS = {
    "Ctrl": _on_either_side(MODKEY_CTRL),
    "Alt": _on_either_side(MODKEY_ALT),
    "Shift": _on_either_side(MODKEY_SHIFT),
    "Win": _on_either_side(MODKEY_WIN),
}
_ALL_MODIFIERS = sum(MODIFIERS.values())


def parse_key(expression: str) -> KeyCondition:
    """Read a key with the modifiers before it.

    Args:
        expression: The key as written, in any letter case.

    Returns:
        The press of that key.

    Raises:
        ValueError: When a modifier or the key is not known. The message says which.
    """
    *modifiers, key = (token.strip() for token in expression.split("-"))
    mod = 0
    for name in modifiers:
        bits = STR_MOD_TABLE.get(name.upper(), 0)
        if not bits & _ALL_MODIFIERS:
            raise ValueError(f"unknown modifier: {name or expression}")
        mod |= bits
    return KeyCondition(_key_code(key, expression), mod)


def _key_code(key: str, expression: str) -> int:
    """Look up the virtual key code of a key.

    Args:
        key: The name of the key, or its code in parentheses.
        expression: The whole expression, for the message when the name is empty.

    Returns:
        The code.

    Raises:
        ValueError: When there is no such key.
    """
    code = get_key_names().str_vk_table.get(key.upper())
    if code is not None:
        return code
    raw = _RAW_CODE.fullmatch(key)
    if raw and 1 <= int(raw[1]) <= _MAX_CODE:
        return int(raw[1])
    raise ValueError(f"unknown key: {key or expression}")


def _one_per_side(key: KeyCondition) -> list[KeyCondition]:
    """Split a key into one for each way of holding its modifiers.

    Args:
        key: The key, in which ``Ctrl`` means either side.

    Returns:
        The same key with the left ones, the right ones, and both sides held, for
        each of the modifiers that did not name a side.
    """
    either = [
        1 << bit
        for bit in range(MODKEY_PLANE_BITS)
        if key.mod & MODKEY_PLANE_MASK & 1 << bit
    ]
    sides = [
        (left, left << MODKEY_PLANE_BITS, left | left << MODKEY_PLANE_BITS)
        for left in (modifier << MODKEY_PLANE_BITS for modifier in either)
    ]
    named = key.mod & ~MODKEY_PLANE_MASK
    return [
        KeyCondition(key.vk, named | sum(held), key.down, key.oneshot)
        for held in product(*sides)
    ]


def put_over(
    weaker: dict[KeyCondition, object], stronger: dict[KeyCondition, object]
) -> None:
    """Add assignments that win over the ones there are.

    `dict.update` is not enough: ``Ctrl-K`` is equal to both ``LCtrl-K`` and
    ``RCtrl-K``, and it would keep the key that was there with the new action.

    Args:
        weaker: The assignments to add to.
        stronger: The ones to add.
    """
    for key, action in stronger.items():
        if key in weaker:
            for old in [other for other in weaker if other == key]:
                replaced = weaker.pop(old)
                if old.mod != key.mod:
                    rest = [part for part in _one_per_side(old) if part != key]
                    weaker.update(dict.fromkeys(rest, replaced))
        weaker[key] = action


def add_modifiers(expression: str, held: int) -> str:
    """Pass modifiers that are held down on to a key to send.

    Args:
        expression: The key to send.
        held: The bits of the modifiers held down.

    Returns:
        The key with those it does not have yet, each on the side that is held.
    """
    own = parse_key(expression).mod
    added = [
        f"{side}{name}-"
        for name, bits in MODIFIERS.items()
        if not own & bits
        for side in "LR"
        if held & bits & STR_MOD_TABLE[f"{side}{name}".upper()]
    ]
    return "".join(added) + expression
