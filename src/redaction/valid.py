"""Tells whether a made-up number could pass for a real one."""

import re

from src.redaction import checks
from src.redaction.identity import SHAPES


def is_valid_iban(value: str) -> bool:
    """The number built from the whole IBAN leaves 1 when divided by 97."""
    plain = re.sub(r"\W", "", value).upper()
    return int("".join(str(int(char, 36)) for char in plain[4:] + plain[:4])) % 97 == 1


def is_iban(value: str) -> bool:
    """Whether it starts with a country and has that country's length."""
    plain = re.sub(r"[\s-]", "", value).upper()
    return re.fullmatch(
        r"[A-Z]{2}\d{2}[A-Z0-9]+", plain
    ) is not None and checks.IBAN_SIZES.get(plain[:2]) == len(plain)


def would_pass(value: str, kind: str) -> bool:
    """Whether someone's system could take this for a real card, bank account or ID."""
    if kind == "card":
        return checks.luhn(value)
    plain = re.sub(r"[ .\-/]", "", value).upper()
    return (is_iban(value) and is_valid_iban(value)) or any(
        check is not None and pattern.fullmatch(value) and check(plain)
        for pattern, check in SHAPES.items()
    )
