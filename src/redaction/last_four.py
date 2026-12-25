"""The end of a made-up card or account number, as models quote it to a person."""

import re
from collections.abc import Iterator
from typing import Final

from src.redaction.checks import count_digits
from src.redaction.shell import Fill

MIN_DIGITS: Final = 7
LAST_FOUR: Final = re.compile(
    r"(?i)(?:\bend(?:ing|s)?(?: (?:in|with|on))?|\blast (?:four|4)(?: digits)?(?: (?:are|is|of))?|[*\u2022\u00b7x\u2026]{2})[ :#*-]{0,3}(?P<end>\d{4})(?!\w)"
)


def last_four(text: str, values: dict[str, str]) -> Iterator[Fill]:
    """The end of a card or account: "ending in 7066", "****7066"."""
    ends = {
        stand_in[-4:]: real[-4:]
        for stand_in, real in values.items()
        if stand_in[-4:].isdigit()
        and real[-4:].isdigit()
        and count_digits(stand_in) >= MIN_DIGITS
    }
    for found in LAST_FOUR.finditer(text):
        if found["end"] in ends:
            yield Fill(
                start=found.start("end"), end=found.end(), value=ends[found["end"]]
            )
