"""What OpenClaw writes around every message. The model needs it as it is."""

import pytest

from src.redaction.openclaw import frame_of, outside_frame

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
    ],
)
def test_openclaws_own_words_are_nobody(words: str) -> None:
    """ "session" got a made-up name once, and so did "End"."""
    # arrange
    own = {"gateway-owner", "openclaw:ctx", "agent=body | session", "End OpenClaw"}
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
