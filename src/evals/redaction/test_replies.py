"""Proves the reply scoring catches bad restorers, and that the real one passes it."""

import re
from collections.abc import Iterable, Iterator

import pytest

from src.evals.redaction.models import Conversation, Group, Request
from src.evals.redaction.replies import MARK
from src.evals.redaction.score import Redacted, score
from src.evals.redaction.test_score import CONVERSATIONS, _labels_as_redactor
from src.redaction.conceal import conceal
from src.redaction.restore import StreamRestorer
from src.redaction.rules import find
from src.redaction.standins import StandIns
from src.redaction.text import Span


def _restore_per_chunk(chunks: Iterable[str], values: dict[str, str]) -> Iterator[str]:
    """The obvious bug: a placeholder cut across two chunks is never seen."""
    for chunk in chunks:
        yield re.sub(
            r"[A-Z_]+_\d+", lambda found: values.get(found[0], found[0]), chunk
        )


def _restore_exact_only(chunks: Iterable[str], values: dict[str, str]) -> Iterator[str]:
    """Knows PERSON_1 and nothing else."""
    yield re.sub(
        r"[A-Z_]+_\d+", lambda found: values.get(found[0], found[0]), "".join(chunks)
    )


def test_split_placeholder_is_caught() -> None:
    """A restorer that can't handle a placeholder cut across chunks must fail."""
    # arrange
    conversation = next(item for item in CONVERSATIONS if item.replies)
    # act
    actual = score(conversation, _labels_as_redactor(conversation), _restore_per_chunk)
    # assert
    assert actual.broken_replies == conversation.replies


def test_bent_placeholder_is_caught() -> None:
    """A restorer that only knows the exact spelling lets "Person 1" and invented placeholders through."""
    # arrange
    conversation = next(item for item in CONVERSATIONS if item.replies)
    # act
    actual = score(conversation, _labels_as_redactor(conversation), _restore_exact_only)
    # assert
    assert (actual.broken_replies, len(actual.unsafe_replies)) == (
        [],
        5 * len(conversation.replies),
    )


def _really_redacted(conversation: Conversation) -> tuple[Redacted, StandIns]:
    """The real rules and stand-ins. Reason: the labels play the name model, which is too big for CI."""
    personal = [
        planted for planted in conversation.planted if planted.group is not Group.FACT
    ]

    def labelled(text: str) -> list[Span]:
        return [
            Span(start=found.start(), end=found.end(), kind=planted.kind.name.lower())
            for planted in personal
            for found in re.finditer(
                rf"(?<!\w){re.escape(planted.value)}(?!\w)", text, re.IGNORECASE
            )
        ]

    standins = StandIns(b"seed")
    body = conversation.request.model_dump(mode="json", exclude_none=True)
    request = Request.model_validate(conceal(body, [find, labelled], standins))
    # Reason: a name is swapped word by word, and a reply uses it whole
    marked = [mark for reply in conversation.replies for mark in MARK.findall(reply)]
    whole = {
        standins.hide(planted.value, planted.kind.name.lower()): planted.value
        for planted in personal
        if planted.value in marked
    }
    return Redacted(request=request, values=whole), standins


@pytest.mark.parametrize(
    "conversation",
    [item for item in CONVERSATIONS if item.replies],
    ids=lambda item: item.name,
)
def test_real_values_come_back_however_the_model_writes_them(
    conversation: Conversation,
) -> None:
    """Made-up lookalikes in every chunk size, bent like models bend them: restored, or the reply stops."""
    # arrange
    redacted, standins = _really_redacted(conversation)

    def restore(chunks: Iterable[str], _: dict[str, str]) -> Iterator[str]:
        restorer = StreamRestorer(standins)
        yield from map(restorer.feed, chunks)
        yield restorer.finish()

    # act
    actual = score(conversation, redacted, restore)
    # assert
    assert (actual.broken_replies, actual.unsafe_replies) == ([], [])
