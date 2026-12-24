"""Lays key tables over one another, so that the stronger assignment works.

Two assignments can be for the same press without being written alike:
``Ctrl-K`` is pressed with the left Ctrl, the right one, or both.
"""

from itertools import product
from typing import Final

from desktop_io.const import MODKEY_PLANE_BITS
from desktop_io.key import KeyCondition

#: An action that stands for none: it takes away what a weaker table assigns.
UNASSIGNED: Final = object()


def put_over(
    weaker: dict[KeyCondition, object], stronger: dict[KeyCondition, object]
) -> None:
    """Add assignments that win over the ones there are.

    `dict.update` would not do: it takes ``LCtrl-K`` for the ``Ctrl-K`` that is
    there, and puts the new action on that, for both sides.

    Args:
        weaker: The assignments to add to. No two of them are for the same press.
        stronger: The ones to add.
    """
    for key, action in stronger.items():
        for old in [other for other in weaker if other == key]:
            replaced = weaker.pop(old)
            rest = [part for part in _split(old, key) if part != key]
            weaker.update(dict.fromkeys(rest, replaced))
        if action is not UNASSIGNED:
            weaker[key] = action


def _split(key: KeyCondition, other: KeyCondition) -> list[KeyCondition]:
    """Split a key by the sides of its modifiers, where another key names a side.

    Args:
        key: The key to split.
        other: The other key.

    Returns:
        Keys that together are for the same presses as the first one. Each is
        either wholly for presses of the other key, or for none of them.
    """
    ways = []
    whole = key.mod
    for bit in range(MODKEY_PLANE_BITS):
        either = 1 << bit
        left = either << MODKEY_PLANE_BITS
        right = left << MODKEY_PLANE_BITS
        if key.mod & either and other.mod & (left | right):
            whole &= ~either
            ways.append((left, right, left | right))
    parts = {whole | sum(held) for held in product(*ways)}
    return [KeyCondition(key.vk, mod, key.down, key.oneshot) for mod in sorted(parts)]
