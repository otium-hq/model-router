"""Text helpers shared by the rules."""

import re
from typing import Final

from pydantic import BaseModel, ConfigDict

DASHES: Final = "\u2010\u2011\u2012\u2013\u2014\u2212"
SPACES: Final = "\u00a0\u2002\u2003\u2007\u2009\u202f"
WIDE_DIGITS: Final = {0xFF10 + digit: str(digit) for digit in range(10)}
LOOKALIKES: Final = (
    dict.fromkeys(map(ord, DASHES), "-")
    | dict.fromkeys(map(ord, SPACES), " ")
    | WIDE_DIGITS
)


INVISIBLE: Final = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")


class Span(BaseModel):
    """One stretch of text to hide."""

    model_config = ConfigDict(frozen=True)

    start: int
    end: int
    kind: str


def flatten(text: str) -> str:
    """Undo spellings that hide a value: odd dashes and spaces, \\n inside JSON, %20 in URLs.

    Keeps the length, so spans still fit the original.
    """
    text = re.sub(r"\\[nrt]", "  ", text.translate(LOOKALIKES))
    text = re.sub(r"%2B", "  +", text, flags=re.IGNORECASE)
    return text.replace("%20", "   ")


def without_invisible(text: str) -> tuple[str, list[int]]:
    """Drop zero-width characters, and say where each kept one was."""
    kept = [i for i, char in enumerate(text) if not INVISIBLE.match(char)]
    return "".join(text[i] for i in kept), kept


# where a name can start or stop inside camelCase and snake_case
CAMEL_START: Final = r"(?:(?<![A-Za-z])|(?-i:(?<=[a-z])(?=[A-Z])))"
WORD_END: Final = r"(?-i:(?![a-z])|(?<=[A-Z])(?![A-Z]))"
