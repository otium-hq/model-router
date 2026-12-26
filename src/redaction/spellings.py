"""How a stand-in may look in what the model answers."""

import re
from functools import lru_cache
from typing import Final

from src.redaction.checks import count_digits, count_letters

CODE: Final = re.compile(
    r"(?<![A-Za-z0-9])(?:PERSON|ADDRESS|EMAIL|PHONE|CARD|ACCOUNT|NUMBER|GOVERNMENT_ID|SECRET)_\d+(?![A-Za-z0-9])"
)
MIN_SPACED_DIGITS: Final = 7


def pattern(stand_in: str) -> str:
    """The stand-in as models bend it: 555-0153 for 555 0153, Secret 1 for SECRET_1."""
    if CODE.fullmatch(stand_in):
        return r"(?i:" + r"(?:\\?[_ ])".join(stand_in.split("_")) + ")(?![A-Za-z0-9])"
    if "@" in stand_in:
        return rf"(?i:{re.escape(stand_in)})(?![\w-])"
    if count_digits(stand_in) >= MIN_SPACED_DIGITS:
        # Reason: an IBAN goes into a form without its spaces, and a key has signs of its own
        first, *_, last = (i for i, c in enumerate(stand_in) if c.isalnum())
        own = re.escape("".join({c for c in stand_in if not c.isalnum()}))
        core = rf"[ ().\-{own}]{{0,3}}".join(filter(str.isalnum, stand_in))
        # Reason: a sign at an end belongs to the value, or it would be there twice
        start, end = (
            "".join(rf"{re.escape(sign)}?" for sign in signs)
            for signs in (stand_in[:first], stand_in[last + 1 :])
        )
        after = r"(?!\w)" if count_letters(stand_in) else r"(?!\d)"
        return rf"(?i:{re.escape(stand_in)}|{start}{core}{end}){after}"
    # Reason: lh7lro for LH7LRO; the real value is right in any case
    return rf"(?i:{re.escape(stand_in)})(?!\w)"


@lru_cache(maxsize=65_536)
def bare(stand_in: str) -> str:
    """Only letters and digits, which no bent spelling changes."""
    return "".join(filter(str.isalnum, stand_in.casefold()))


def spelled_like(stand_in: str, real: str) -> str:
    """The real name in the capitals the model used."""
    if stand_in.islower():
        return real.lower()
    if stand_in.isupper():
        return real.upper()
    return real.capitalize() if real.islower() or real.isupper() else real
