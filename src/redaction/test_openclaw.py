"""What OpenClaw writes around every message. The model needs it as it is."""

import pytest

from src.redaction.conceal import Body, conceal
from src.redaction.openclaw import frame_of, outside_frame
from src.redaction.standins import StandIns
from src.redaction.text import Span

STAMP = "[Tue 2026-12-29 15:28 CST]"


@pytest.mark.parametrize(
    ("found", "left"),
    [
        ("[Tue", []),
        ("Tue 2026-12-29 15:28 CST", []),
        (STAMP, []),
        ("15:28 CST] 12 Elm Road", ["12 Elm Road"]),
        ("12 Elm Road", ["12 Elm Road"]),
    ],
)
def test_a_time_is_never_hidden_and_what_follows_still_is(
    found: str, left: list[str]
) -> None:
    """The people model took one in seven for an address."""
    # arrange
    text = f"{STAMP} 12 Elm Road, come by"
    start = text.index(found)
    # act
    spans = outside_frame(frame_of(text), start, start + len(found))
    # assert
    assert [text[first:last] for first, last in spans] == left


@pytest.mark.parametrize(
    "stamp", ["[Wed 2027-10-27 21:22:05 GMT+2]", "[Sun 2027-01-03 08:00 UTC]"]
)
def test_other_ways_to_write_the_zone(stamp: str) -> None:
    """Homes are in many zones."""
    assert outside_frame(frame_of(f"{stamp} hi"), 0, len(stamp)) == []


@pytest.mark.parametrize(
    "words",
    [
        '{"sender":{"id":"gateway-owner"}}',
        "Conversation info: \u27e6openclaw:ctx\u27e7",
        "Runtime: agent=body | session=agent:body:main | host=x",
        "End OpenClaw runtime context.",
        'call browser with {"action":"requestLogin","target":"host","targetId":"<that tab>"}',
    ],
)
def test_openclaws_own_words_are_nobody(words: str) -> None:
    """ "session" got a made-up name once, and so did "End". After "Login", "host" looks like a password."""
    # arrange
    own = {
        "gateway-owner",
        "openclaw:ctx",
        "agent=body | session",
        "End OpenClaw",
        'host"',
    }
    found = next(word for word in own if word in words)
    start = words.index(found)
    # act
    actual = outside_frame(frame_of(words), start, start + len(found))
    # assert
    assert actual == []


def test_a_name_inside_the_frame_is_still_somebody() -> None:
    """Over Matrix the sender's real name is in there."""
    text = '{"sender":{"id":"@niamh:zubiri.example","name":"Niamh Zubiri"}}'
    start = text.index("Niamh Zubiri")

    actual = outside_frame(frame_of(text), start, start + 12)

    assert actual == [(start, start + 12)]


def test_a_word_found_elsewhere_stays_in_openclaws_own_lines() -> None:
    """The model looks for "End turn instructions." by name, and got "Navararan turn instructions."."""
    # arrange
    lines = "Be short.\nEnd turn instructions.\nEnd OpenClaw runtime context."
    body: Body = {"messages": [{"content": lines}, {"content": "Ask Jo End"}]}

    def end(text: str) -> list[Span]:
        start = text.find("Jo End")
        return [Span(start=start, end=start + 6, kind="person")] if start >= 0 else []

    # act
    actual = conceal(body, [end], StandIns(seed=b"test"))
    # assert
    messages = actual["messages"]
    assert isinstance(messages, list)
    assert messages[0] == {"content": lines}
    assert messages[1] != {"content": "Ask Jo End"}
