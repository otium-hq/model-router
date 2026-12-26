"""Puts the real values back into what the model answers."""

import re
from collections.abc import Iterator
from functools import lru_cache
from typing import Final

from src.redaction.checks import count_digits, count_letters
from src.redaction.last_four import last_four
from src.redaction.links import LINK, trimmed
from src.redaction.phones import with_local_phones
from src.redaction.shell import Fill, fill_command, without_overlaps
from src.redaction.standins import StandIns
from src.redaction.walk import Piece, walk_packed

CODE: Final = re.compile(
    r"(?<![A-Za-z0-9])(?:PERSON|ADDRESS|EMAIL|PHONE|CARD|ACCOUNT|NUMBER|GOVERNMENT_ID|SECRET)_\d+(?![A-Za-z0-9])"
)
UNKNOWN: Final = "[unknown]"
SHELL_FIELDS: Final = frozenset({"command", "cmd"})
MIN_SPACED_DIGITS: Final = 7
MIN_ANYWHERE: Final = 7
# So many can't be next to each other by accident
SURE_DIGITS: Final = 9


class UnrestorableError(Exception):
    """A stand-in is left with no real value. The action must stop, not run with it."""


def _pattern(stand_in: str) -> str:
    """The stand-in as models bend it: 555-0153 for 555 0153, Secret 1 for SECRET_1."""
    if CODE.fullmatch(stand_in):
        return r"(?i:" + r"(?:\\?[_ ])".join(stand_in.split("_")) + ")(?![A-Za-z0-9])"
    if "@" in stand_in:
        return rf"(?i:{re.escape(stand_in)})(?![\w-])"
    if count_digits(stand_in) >= MIN_SPACED_DIGITS:
        # Reason: an IBAN goes into a form without its spaces
        signs = r"[ ().-]{0,3}".join(filter(str.isalnum, stand_in))
        start = rf"\{stand_in[0]}?" if stand_in[0] in "+(" else ""
        end = r"(?!\w)" if count_letters(stand_in) else r"(?!\d)"
        return rf"{start}(?i:{signs}){end}"
    # Reason: lh7lro for LH7LRO; the real value is right in any case
    return rf"(?i:{re.escape(stand_in)})(?!\w)"


@lru_cache(maxsize=65_536)
def _bare(stand_in: str) -> str:
    """Only letters and digits, which no bent spelling changes."""
    return "".join(filter(str.isalnum, stand_in.casefold()))


def _spelled_like(stand_in: str, real: str) -> str:
    if stand_in.islower():
        return real.lower()
    if stand_in.isupper():
        return real.upper()
    return real.capitalize() if real.islower() or real.isupper() else real


def _names(text: str, standins: StandIns) -> Iterator[Fill]:
    if not standins.names:
        return
    real_names = {name.lower(): real for name, real in standins.names.items()}
    # Reason: a made-up name in a link the model wrote itself would give a believable wrong one
    skipped = [
        found.span()
        for found in LINK.finditer(text)
        if trimmed(found[0]) not in standins.links
    ]
    any_name = "|".join(map(re.escape, real_names))
    for found in re.finditer(rf"(?i)(?<![^\W_])(?:{any_name})(?=s?(?![^\W_]))", text):
        if not any(start <= found.start() < end for start, end in skipped):
            real = _spelled_like(found[0], real_names[found[0].lower()])
            yield Fill(start=found.start(), end=found.end(), value=real)


def _find(text: str, standins: StandIns) -> list[Fill]:
    """Every stand-in in a text, and what goes there."""
    # Reason: a contact list has 1000 stand-ins, and building a pattern for each at every chunk takes minutes
    bare = "".join(filter(str.isalnum, text.casefold()))
    fills = [
        Fill(start=found.start(), end=found.end(), value=real)
        for stand_in, real in with_local_phones(standins.values).items()
        if _bare(stand_in) in bare
        for found in re.finditer(rf"(?<!\w){_pattern(stand_in)}", text)
    ]
    fills += last_four(text, standins.values)
    fills += _names(text, standins)
    return without_overlaps(fills)


def _check_none_left(text: str, standins: StandIns) -> None:
    """The last look before a person or a tool gets it."""
    low = text.casefold()
    left = [
        stand_in
        for stand_in in (*standins.values, *standins.names)
        if len(stand_in) >= MIN_ANYWHERE and stand_in.casefold() in low
    ]
    # Reason: Marengo is a place, MarenHalloway isn't
    left += [
        name
        for name in standins.names
        if len(name) < MIN_ANYWHERE
        and re.search(
            rf"(?<![A-Za-z])(?:{name}(?![a-z])|(?i:{name})(?![A-Za-z]))", text
        )
    ]
    left += [found[0] for found in CODE.finditer(text)]
    bare = "".join(filter(str.isalnum, low))
    left += [
        stand_in
        for stand_in in with_local_phones(standins.values)
        if count_digits(stand_in) >= SURE_DIGITS and _bare(stand_in) in bare
    ]
    if left:
        raise UnrestorableError(f"{len(left)} stand-ins have no real value here")


def _fill_text(text: str, fills: list[Fill]) -> str:
    parts: list[str] = []
    done = 0
    for fill in fills:
        parts += [text[done : fill.start], fill.value]
        done = fill.end
    return "".join(parts) + text[done:]


def restore_text(text: str, standins: StandIns, is_thinking: bool = False) -> str:
    """Put real values into a finished reply. In thinking, a made-up code only goes.

    Raises:
        UnrestorableError: If a stand-in would be left in it

    """
    restored = _fill_text(text, _find(text, standins))
    if is_thinking:  # Reason: left in, it could get a real value next turn
        restored = CODE.sub(UNKNOWN, restored)
    _check_none_left(restored, standins)
    return restored


def restore_call(arguments: str, standins: StandIns) -> str:
    """Put real values into a tool call's arguments, which are JSON in a string.

    Raises:
        UnrestorableError: If a stand-in would be left in it
        UnsafeSpotError: If a value can't be quoted safely in a command

    """

    def fill(piece: Piece) -> str:
        fills = _find(piece.text, standins)
        if piece.field in SHELL_FIELDS and not piece.is_number:
            return fill_command(piece.text, fills)
        return _fill_text(piece.text, fills)

    restored = walk_packed(arguments, fill)
    _check_none_left(restored, standins)
    return restored


class StreamRestorer:
    """Puts real values into a reply while it's being written.

    Holds back the last few words, in case a stand-in isn't finished yet.
    """

    def __init__(self, standins: StandIns, is_thinking: bool = False) -> None:
        """Take this conversation's stand-ins; they may not change while it's in use."""
        longest = max(map(len, (*standins.values, *standins.names)), default=0)
        # Reason: bent spellings are longer, like +1 (436) 555-0153
        self._held_back = 2 * longest + 24 if longest else 0
        self._standins = standins
        self._is_thinking = is_thinking
        self._waiting = ""

    def feed(self, chunk: str) -> str:
        """Take the next piece, and return what's safe to show. Often that's nothing yet.

        Raises:
            UnrestorableError: Before a stand-in without a real value gets out

        """
        self._waiting += chunk
        cut = (
            self._waiting.rfind(" ", 0, max(len(self._waiting) - self._held_back, 0))
            + 1
        )
        for fill in _find(self._waiting, self._standins):
            if fill.start < cut < fill.end:
                cut = fill.start
        ready, self._waiting = self._waiting[:cut], self._waiting[cut:]
        return restore_text(ready, self._standins, self._is_thinking)

    def finish(self) -> str:
        """Return the rest. Raises like feed."""
        ready, self._waiting = self._waiting, ""
        return restore_text(ready, self._standins, self._is_thinking)
