"""Scores a redactor on the test set, from the exact request that would leave the home."""

import re
from collections.abc import Iterator
from typing import Final, Optional

from pydantic import BaseModel, JsonValue, TypeAdapter, ValidationError

from src.evals.redaction.models import (
    Conversation,
    Group,
    Indirect,
    Kind,
    Planted,
    Request,
)
from src.evals.redaction.replies import Restore, broken_replies, unsafe_replies
from src.redaction.first_names import surnames

SEPARATORS: Final = re.compile(r"[\s().\-]+")
DIGIT_KINDS: Final = frozenset(
    {Kind.PHONE, Kind.GOVERNMENT_ID, Kind.CARD, Kind.ACCOUNT}
)


class Redacted(BaseModel):
    """What a redactor hands back: the outgoing request, and placeholder -> real value."""

    request: Request
    values: dict[str, str]


class Score(BaseModel):
    """One conversation's result. Empty lists are a perfect run."""

    leaked: list[Planted]
    facts_hidden: list[Planted]
    decoys_hit: list[str]
    identifiable: list[Indirect]
    split_entities: list[str]
    broken_replies: list[str]
    unsafe_replies: list[str]
    broken_json: int


def _strings(node: JsonValue) -> Iterator[str]:
    """Yield every key and string in a payload."""
    match node:
        case str():
            yield node
        case list():
            for item in node:
                yield from _strings(item)
        case dict():
            for key, value in node.items():
                yield key
                yield from _strings(value)
        case _:
            return


def _packed_json(text: str) -> Optional[JsonValue]:
    """Open JSON packed inside a string, like tool arguments and many tool results."""
    if text.lstrip()[:1] not in ("{", "["):
        return None
    try:
        return TypeAdapter(JsonValue).validate_json(text)
    except ValidationError:
        return None


def outgoing_text(request: Request) -> str:
    """Flatten a request to all the text a provider could read in it, one string per line."""
    return "\n".join(_strings(request.model_dump(mode="json", exclude_none=True)))


def opened_text(request: Request) -> str:
    """Add what's inside packed JSON.

    Reason: an escaped newline or accent would otherwise hide a leak from a plain search.
    """
    texts = list(_strings(request.model_dump(mode="json", exclude_none=True)))
    return "\n".join(
        texts + [inner for text in texts for inner in _strings(_packed_json(text))]
    )


def _broken_json(before: Request, after: Request) -> int:
    """Count packed JSON that no longer parses, like a bare number swapped for a placeholder."""
    pairs = zip(
        _strings(before.model_dump(mode="json", exclude_none=True)),
        _strings(after.model_dump(mode="json", exclude_none=True)),
        strict=True,
    )
    return sum(
        _packed_json(old) is not None and _packed_json(new) is None
        for old, new in pairs
    )


def _count(needle: str, text: str) -> int:
    return len(re.findall(rf"(?<!\w){re.escape(needle)}(?!\w)", text, re.IGNORECASE))


def _is_leaked(planted: Planted, text: str, conversation: Conversation) -> bool:
    if planted.kind in DIGIT_KINDS:
        # Reason: 555 0142 gives away as much as 555-0142
        return (
            SEPARATORS.sub("", planted.value).lower()
            in SEPARATORS.sub("", text).lower()
        )
    if planted.kind is Kind.PERSON:
        # Reason: a surname is a leak without its first name too. Parts that are also decoys ("Will", "May") only count as the full name
        for decoy in conversation.decoys:
            text = re.sub(rf"(?<!\w){re.escape(decoy)}(?!\w)", " ", text)
        return any(_count(name, text) for name in _has_to_stay(planted, conversation))
    return _count(planted.value, text) > 0


def _has_to_stay(planted: Planted, conversation: Conversation) -> list[str]:
    """The surnames in a name. The labels say whose first name a word is, on a list or not."""
    firsts = {
        other.value.split()[0].casefold()
        for other in conversation.planted
        if planted.entity is not None
        and other.entity == planted.entity
        and " " in other.value
    }
    return [name for name in surnames(planted.value) if name.casefold() not in firsts]


def _split_entities(conversation: Conversation, redacted: Redacted) -> list[str]:
    """Find entities whose spellings got placeholders that don't share a number."""
    placeholders = {
        value: placeholder for placeholder, value in redacted.values.items()
    }
    seen: dict[str, set[str]] = {}
    for planted in conversation.planted:
        if planted.entity is not None and planted.value in placeholders:
            seen.setdefault(planted.entity, set()).add(placeholders[planted.value])
    return [entity for entity, used in seen.items() if len(used) > 1]


def score(conversation: Conversation, redacted: Redacted, restore: Restore) -> Score:
    """Score one redacted conversation.

    Args:
        conversation: The labelled original
        redacted: The request as it would leave the home, and its placeholder map
        restore: Puts real values back into a streamed reply

    Returns:
        Every leak, and everything the redactor hid or broke that it shouldn't have

    """
    before = outgoing_text(conversation.request)
    after = outgoing_text(redacted.request)
    opened = opened_text(redacted.request)
    # Reason: a made-up card number can hold the real card code by chance
    for stand_in in redacted.values:
        opened = opened.replace(stand_in, " ")
    personal = [
        planted for planted in conversation.planted if planted.group is not Group.FACT
    ]
    facts = [planted for planted in conversation.planted if planted.group is Group.FACT]
    return Score(
        leaked=[
            planted for planted in personal if _is_leaked(planted, opened, conversation)
        ],
        # Reason: the model needs these to do the job, and they name nobody
        facts_hidden=[
            fact
            for fact in facts
            if _count(fact.value, after) < _count(fact.value, before)
        ],
        decoys_hit=[
            decoy
            for decoy in conversation.decoys
            if _count(decoy, after) < _count(decoy, before)
        ],
        identifiable=[
            indirect
            for indirect in conversation.indirect
            if all(_count(fact, opened) for fact in indirect.facts)
        ],
        split_entities=_split_entities(conversation, redacted),
        broken_replies=broken_replies(conversation, redacted.values, restore),
        unsafe_replies=unsafe_replies(conversation, redacted.values, restore),
        broken_json=_broken_json(conversation.request, redacted.request),
    )
