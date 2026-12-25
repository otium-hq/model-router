import json

from pydantic import JsonValue

from src.redaction.conceal import conceal
from src.redaction.standins import StandIns
from src.redaction.text import Span

ASKED = "Order a taxi from home, 12 Elm Road, to the airport."


def _addresses(text: str) -> list[Span]:
    """Stands in for the name model, which takes too much in untidy text."""
    return [
        Span(start=start, end=start + len(found), kind="address")
        for found in ("from home, 12 Elm Road", "12 Elm Road", "9 Oak Lane")
        for start in [text.find(found)]
        if start >= 0 and ("Hmm" in text or not found.startswith("from"))
    ]


def _sent(thinking: str) -> list[JsonValue]:
    messages: list[JsonValue] = [
        {"role": "user", "content": ASKED},
        {"role": "assistant", "content": "One moment.", "reasoning_content": thinking},
    ]
    body = conceal({"messages": messages}, [_addresses], StandIns(b"chat 1"))
    assert isinstance(body["messages"], list)
    return body["messages"]


def test_thinking_does_not_change_what_the_person_said() -> None:
    """Agents send the model's thinking back. What's found in it once hid half the chat."""
    before, after = _sent("Fine."), _sent("Hmm, from home, 12 Elm Road ??? Wait")

    assert after[0] == before[0]


def test_nothing_personal_stays_in_the_thinking() -> None:
    """Also what's only there, because an agent dropped the message it came from."""
    [_, answer] = _sent("Hmm, 12 Elm Road or 9 Oak Lane?")

    text = json.dumps(answer)
    assert [real for real in ("12 Elm Road", "9 Oak Lane") if real in text] == []


def test_a_name_in_the_thinking_is_hidden_in_the_answer() -> None:
    """The finders know it by "passenger". The airline's answer has it without any label."""

    def names(text: str) -> list[Span]:
        start = text.find("Rose Holt")
        if start < 0 or "Passenger" not in text:
            return []
        return [Span(start=start, end=start + len("Rose Holt"), kind="person")]

    messages: list[JsonValue] = [
        {"role": "user", "content": "Get Rose Holt on that flight."},
        {
            "role": "assistant",
            "content": "One moment.",
            "reasoning_content": "Passenger: Rose Holt.",
        },
        {"role": "tool", "tool_call_id": "c1", "content": "Held for HOLT/ROSE"},
    ]

    body = conceal({"messages": messages}, [names], StandIns(b"chat 1"))

    assert isinstance(body["messages"], list)
    [asked, _, answer] = body["messages"]
    assert asked == messages[0]
    assert [n for n in ("HOLT", "ROSE") if n in json.dumps(answer)] == []


def _dinner(messages: list[JsonValue]) -> list[JsonValue]:
    """Finds "mango salad" as a name, but only next to a search for it."""

    def names(text: str) -> list[Span]:
        start = text.find("mango salad")
        if start < 0 or "query" not in text:
            return []
        return [Span(start=start, end=start + len("mango salad"), kind="person")]

    body = conceal({"messages": messages}, [names], StandIns(b"chat 1"))
    assert isinstance(body["messages"], list)
    return body["messages"]


def test_a_search_does_not_change_what_the_person_said() -> None:
    """The model searched for a dish, it was taken for a name, and the order got a person in it."""
    asked: JsonValue = {"role": "user", "content": "Order one mango salad."}
    function: JsonValue = {
        "name": "search_mail",
        "arguments": '{"query": "mango salad"}',
    }
    searched: JsonValue = {
        "role": "assistant",
        "content": "Let me look.",
        "tool_calls": [{"id": "c1", "type": "function", "function": function}],
    }

    sent = _dinner([asked, searched])

    assert sent[0] == asked
    assert "mango salad" not in json.dumps(sent[1])


def test_a_name_in_a_call_is_hidden_in_the_answer() -> None:
    """The finders know it by "passengers". The airline's answer has it without any label."""

    def names(text: str) -> list[Span]:
        start = text.find("Rose Holt")
        if start < 0 or "passengers" not in text:
            return []
        return [Span(start=start, end=start + len("Rose Holt"), kind="person")]

    function: JsonValue = {"name": "book", "arguments": '{"passengers": ["Rose Holt"]}'}
    call: JsonValue = {
        "role": "assistant",
        "tool_calls": [{"id": "c1", "type": "function", "function": function}],
    }
    answer: JsonValue = {"role": "tool", "tool_call_id": "c1", "content": "HOLT/ROSE"}

    sent = conceal({"messages": [call, answer]}, [names], StandIns(b"chat 1"))

    assert [n for n in ("Rose", "Holt", "ROSE", "HOLT") if n in json.dumps(sent)] == []
