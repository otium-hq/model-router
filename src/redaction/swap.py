"""Puts stand-ins in the place of found values."""

import re
from collections.abc import Callable, Set as AbstractSet
from typing import Final

from src.redaction.links import links_in
from src.redaction.openclaw import FRAME
from src.redaction.standins import StandIns
from src.redaction.walk import Piece

# Up to this long, a name can be a normal word in small letters
SHORT_NAME: Final = 5


def _spellings(value: str, kind: str) -> str:
    """Any case, but "Will" isn't "will"."""
    if kind == "family":
        # Reason: each of its spellings is found by itself, also in "scan_zubiri_2027"
        return rf"(?<![^\W\d_]){re.escape(value)}(?![^\W\d_])"
    if kind == "person" and len(value) <= SHORT_NAME:
        return rf"(?<!\w)(?:{re.escape(value)}|{re.escape(value.upper())})(?!\w)"
    return rf"(?<!\w)(?i:{re.escape(value)})(?!\w)"


def swapper(
    found: dict[str, str], standins: StandIns, codes: AbstractSet[str] = frozenset()
) -> Callable[[Piece], str]:
    """Puts a stand-in for each of these values wherever it occurs, except in OpenClaw's own words.

    Args:
        found: The values to hide, and their kinds
        standins: This conversation's stand-ins; new ones are added
        codes: Which of them become ACCOUNT_1 instead of something that looks real

    """
    if not found:
        return lambda piece: piece.text
    kinds = {value.casefold(): kind for value, kind in found.items()}
    coded = {value.casefold() for value in codes}
    longest_first = sorted(found, key=len, reverse=True)
    values = "|".join(_spellings(value, found[value]) for value in longest_first)
    # Reason: with somebody called End in the chat, the model lost "End turn instructions."
    anywhere = re.compile(rf"(?P<own>{FRAME.pattern})|{values}")

    def hide(match: re.Match[str]) -> str:
        value = match[0]
        if match["own"]:
            return value
        key = value.casefold()
        return standins.hide(value, kinds[key], coded=key in coded)

    def swap(piece: Piece) -> str:
        hidden = anywhere.sub(hide, piece.text)
        standins.links |= links_in(hidden)
        return hidden

    return swap
