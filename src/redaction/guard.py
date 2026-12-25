"""Stops a tool call that holds a value nobody mentioned. Runs on what the model wrote, before restoring."""

import re
from collections.abc import Set as AbstractSet
from typing import Final

from src.redaction.checks import count_digits
from src.redaction.contact import contacts
from src.redaction.walk import Piece, walk_packed

FIELD_WORD: Final = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")
COUNTS: Final = frozenset(
    {"page", "line", "row", "step", "episode", "season", "track", "of", "max", "min"}
)
# Reason: +1 or 0 in front, the rest is the same number
PHONE_TAIL: Final = 9


class UnseenValueError(Exception):
    """The model put in an account, address or phone number that isn't in the conversation."""


def _squeezed(text: str) -> str:
    return re.sub(r"[\s().\-/]+", "", text).casefold()


def _is_seen(value: str, sent: str) -> bool:
    """Whole, not as part of a longer number: the 1 in 12 wasn't mentioned."""
    if re.search(rf"(?<!\w){re.escape(value)}(?!\w)", sent, re.IGNORECASE):
        return True
    squeezed = _squeezed(value)
    return len(squeezed) > 6 and squeezed in _squeezed(sent)


def _names_hidden_kind(field: str, kinds: AbstractSet[str]) -> bool:
    words = {word.lower().removesuffix("s") for word in FIELD_WORD.findall(field)}
    return words.isdisjoint(COUNTS) and not words.isdisjoint(
        word for kind in kinds for word in kind.split("_") if len(word) > 2
    )


def check_call(arguments: str, sent: str, kinds: AbstractSet[str]) -> None:
    """Check a tool call before its stand-ins are swapped back.

    Args:
        arguments: The call's JSON, as the model wrote it
        sent: Everything the model was sent, stand-ins included
        kinds: The kinds of value hidden in this conversation

    Raises:
        UnseenValueError: If a field named like a hidden kind, an email address
            or a phone number holds something the model was never sent

    """
    if not kinds:
        return

    def check(piece: Piece) -> str:
        text = piece.text.strip()
        in_field = piece.field is not None and _names_hidden_kind(piece.field, kinds)
        # Reason: account_type "savings" is no account
        if in_field and count_digits(text) and not _is_seen(text, sent):
            raise UnseenValueError(f"{piece.field} isn't from the conversation")
        for span in contacts(piece.text):
            value = piece.text[span.start : span.end]
            digits = re.sub(r"\D", "", value)[-PHONE_TAIL:]
            known = _is_seen(value, sent) or (
                span.kind == "phone" and digits in re.sub(r"\D", "", sent)
            )
            if not known:
                raise UnseenValueError(f"this {span.kind} isn't from the conversation")
        return piece.text

    walk_packed(arguments, check)
