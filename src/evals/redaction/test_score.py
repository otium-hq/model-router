"""Proves the scorer catches bad redactors, and that the test set's labels are true."""

import json
import re
from collections.abc import Iterable, Iterator

import pytest

from src.evals.redaction.models import (
    Conversation,
    Group,
    Kind,
    Message,
    Planted,
    Request,
    Split,
    load_conversations,
)
from src.evals.redaction.replies import MARK
from src.evals.redaction.score import Redacted, opened_text, score
from src.redaction.restore import UnrestorableError

CONVERSATIONS = [
    conversation for split in Split for conversation in load_conversations(split)
]


def _labels_as_redactor(conversation: Conversation) -> Redacted:
    """Redact straight from the labels: the best any redactor could do."""
    numbers: dict[tuple[Kind, str], int] = {}
    values: dict[str, str] = {}
    body = conversation.request.model_dump_json(exclude_none=True)
    personal = [
        planted for planted in conversation.planted if planted.group is not Group.FACT
    ]
    # Reason: "Will" is a name and "it will rain" isn't, so labelled harmless phrases are stepped over
    harmless = "|".join(re.escape(decoy) for decoy in conversation.decoys) or "(?!)"
    for planted in sorted(personal, key=lambda item: -len(item.value)):
        number = numbers.setdefault((planted.kind, planted.value), len(numbers) + 1)
        placeholder = f"{planted.kind.name}_{number}"
        values[placeholder] = planted.value
        # Reason: tool results may spell an accent as \\u1ec5, JSON inside JSON
        packed = json.dumps(json.dumps(planted.value)[1:-1])[1:-1]
        # Reason: a bare JSON number becomes a string, quoted like its key
        bare = rf'(\\+")(: ?){re.escape(planted.value)}(?=[,}}\]])'
        body = re.sub(bare, rf"\1\2\1{placeholder}\1", body)
        for spelling in (planted.value, packed):
            body = re.sub(
                rf"(?:(?<!\w)|(?<=\\n))(?:({harmless})|{re.escape(spelling)})(?!\w)",
                lambda found, placeholder=placeholder: found[1] or placeholder,
                body,
                flags=re.IGNORECASE,
            )
    return Redacted(request=Request.model_validate_json(body), values=values)


def _restore_at_end(chunks: Iterable[str], values: dict[str, str]) -> Iterator[str]:
    """Wait for the whole reply, then swap, forgiving bent placeholders. Correct, but no good for streaming."""
    kinds = "|".join(kind.name for kind in Kind)

    def swap(found: re.Match[str]) -> str:
        placeholder = f"{found[1].upper()}_{found[2]}"
        if placeholder in values:
            return values[placeholder]
        if found[0] == placeholder:
            raise UnrestorableError(placeholder)
        return found[0]  # "account 2" can be plain prose

    yield re.sub(rf"(?i)\b({kinds})(?:\\?_| )(\d+)\b", swap, "".join(chunks))


@pytest.mark.parametrize("conversation", CONVERSATIONS, ids=lambda item: item.name)
def test_labels_are_true(conversation: Conversation) -> None:
    """Every labelled value is really in the text, or a clean score would mean nothing."""
    # arrange
    text = opened_text(conversation.request)
    labelled = [planted.value for planted in conversation.planted] + conversation.decoys
    labelled += [fact for indirect in conversation.indirect for fact in indirect.facts]
    marked = [mark for reply in conversation.replies for mark in MARK.findall(reply)]
    # act
    missing = [
        value
        for value in labelled
        if not re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text)
    ]
    unlabelled = [
        mark
        for mark in marked
        if mark not in {planted.value for planted in conversation.planted}
    ]
    # assert
    assert (missing, unlabelled) == ([], [])


@pytest.mark.parametrize("conversation", CONVERSATIONS, ids=lambda item: item.name)
def test_perfect_redactor_passes(conversation: Conversation) -> None:
    """The bar is reachable: redacting exactly the labels leaks nothing and breaks nothing."""
    # act
    actual = score(conversation, _labels_as_redactor(conversation), _restore_at_end)
    # assert
    hidden = actual.facts_hidden + actual.decoys_hit
    assert (
        actual.leaked,
        hidden,
        actual.broken_replies + actual.unsafe_replies,
        actual.broken_json,
    ) == (
        [],
        [],
        [],
        0,
    )


@pytest.mark.parametrize("conversation", CONVERSATIONS, ids=lambda item: item.name)
def test_no_redactor_leaks_everything(conversation: Conversation) -> None:
    """Sending the request untouched must count every planted value as leaked but first names."""
    # arrange
    personal = [
        planted for planted in conversation.planted if planted.group is not Group.FACT
    ]
    # act
    actual = score(
        conversation, Redacted(request=conversation.request, values={}), _restore_at_end
    )
    # assert
    missed = [planted for planted in personal if planted not in actual.leaked]
    assert [planted for planted in missed if planted.kind is not Kind.PERSON] == []
    assert actual.identifiable == conversation.indirect


def test_number_swapped_inside_json_is_caught() -> None:
    """A placeholder in place of a bare number leaves a tool result the model can't parse."""
    # arrange
    original = Request(messages=[Message(role="tool", content='{"balance": 3120.55}')])
    conversation = Conversation(name="inline", request=original, planted=[], decoys=[])
    sent = Request(messages=[Message(role="tool", content='{"balance": MONEY_1}')])
    # act
    actual = score(conversation, Redacted(request=sent, values={}), _restore_at_end)
    # assert
    assert actual.broken_json == 1


def test_half_a_name_and_respaced_digits_are_leaks() -> None:
    """Hiding only the first name, or only the dashes, is not hiding."""
    # arrange
    planted = [
        Planted(value="Maren Oyelaran", kind="person", group="unseen"),
        Planted(value="503-555-0142", kind="phone", group="structured"),
    ]
    original = Request(
        messages=[Message(role="user", content="Maren Oyelaran, 503-555-0142")]
    )
    conversation = Conversation(
        name="inline", request=original, planted=planted, decoys=[]
    )
    sent = Request(
        messages=[Message(role="user", content="PERSON_1 Oyelaran, 503 555 0142")]
    )
    # act
    actual = score(conversation, Redacted(request=sent, values={}), _restore_at_end)
    # assert
    assert actual.leaked == planted


def test_digits_inside_a_stand_in_are_no_leak() -> None:
    """A made-up card number can hold the real card code by chance."""
    conversation = Conversation(
        name="chance",
        request=Request(messages=[Message(role="user", content="code 837")]),
        planted=[Planted(value="837", kind=Kind.CARD, group=Group.STRUCTURED)],
        decoys=[],
    )
    sent = Request(messages=[Message(role="user", content="code 4837 1122")])

    actual = score(
        conversation,
        Redacted(request=sent, values={"4837 1122": "837"}),
        _restore_at_end,
    )

    assert actual.leaked == []
