"""Finds personal values by format alone, no model."""

from typing import Final

from src.redaction.addresses import addresses
from src.redaction.contact import contacts, people
from src.redaction.identity import long_numbers, named, shapes
from src.redaction.codes import far_codes
from src.redaction.message import in_message
from src.redaction.reach import far_passwords
from src.redaction.secrets import codes, keys, passwords
from src.redaction.text import INVISIBLE, Span, flatten, without_invisible
from src.redaction.wallets import wallets

RULES: Final = (
    contacts,
    people,
    shapes,
    named,
    long_numbers,
    codes,
    passwords,
    keys,
    wallets,
    far_passwords,
    far_codes,
    in_message,
    addresses,
)


def find(text: str) -> list[Span]:
    """Return every span to hide. Spans may overlap."""
    if INVISIBLE.search(text):
        visible, kept = without_invisible(text)
        return [
            Span(start=kept[span.start], end=kept[span.end - 1] + 1, kind=span.kind)
            for span in find(visible)
        ]
    flat = flatten(text)
    return [span for rule in RULES for span in rule(flat)]
