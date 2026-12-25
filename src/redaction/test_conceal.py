import json

from pydantic import JsonValue

from src.redaction.conceal import Body, conceal
from src.redaction.rules import find
from src.redaction.standins import StandIns
from src.redaction.text import Span


def people(text: str) -> list[Span]:
    """Stands in for the model that finds names."""
    return [
        Span(start=start, end=start + len(name), kind="person")
        for name in ("Niamh Zubiri",)
        for start in range(len(text))
        if text.startswith(name, start)
    ]


def sent(*messages: JsonValue) -> tuple[list[JsonValue], StandIns]:
    """The messages as they'd leave the home."""
    standins = StandIns(seed=b"chat 1")
    body = conceal({"model": "m", "messages": [*messages]}, [find, people], standins)
    return messages_of(body), standins


def messages_of(body: Body) -> list[JsonValue]:
    """A request's messages."""
    assert isinstance(body["messages"], list)
    return body["messages"]


def text_of(message: JsonValue) -> str:
    """A message's content."""
    assert isinstance(message, dict)
    assert isinstance(message["content"], str)
    return message["content"]


def test_value_is_swapped_and_the_rest_stays() -> None:
    """The happy path."""
    [message], standins = sent(
        {"role": "user", "content": "Pay account 8820417736, 84.50 by Friday."}
    )

    [stand_in] = standins.values
    assert message == {
        "role": "user",
        "content": f"Pay account {stand_in}, 84.50 by Friday.",
    }


def test_label_and_value_in_separate_fields() -> None:
    """The rules see the whole message, not one string at a time."""
    content = json.dumps({"rows": [{"label": "passport no", "value": "X48291"}]})

    [message], _ = sent({"role": "tool", "tool_call_id": "a", "content": content})

    assert "X48291" not in text_of(message)
    assert "passport no" in text_of(message)


def test_json_stays_json_byte_for_byte_around_the_value() -> None:
    """A number stays a number, and odd spacing survives."""
    content = '{"account":  8820417736,\n "note": "caf\\u00e9", "due": 84.50}'

    [message], standins = sent(
        {"role": "tool", "tool_call_id": "a", "content": content}
    )

    [stand_in] = standins.values
    assert text_of(message) == content.replace("8820417736", stand_in)
    assert json.loads(text_of(message))["account"] == int(stand_in)


def test_json_inside_json_is_opened() -> None:
    """A tool result that quotes another one."""
    content = json.dumps({"body": json.dumps({"iban": "DE89370400440532013000"})})

    [message], _ = sent({"role": "tool", "tool_call_id": "a", "content": content})

    assert "DE89370400440532013000" not in text_of(message)
    assert "iban" in json.loads(json.loads(text_of(message))["body"])


def test_value_found_once_is_hidden_everywhere() -> None:
    """Also in another message, without its label, in an older tool call, and as a JSON key."""
    call: JsonValue = {
        "id": "a",
        "type": "function",
        "function": {"name": "find", "arguments": '{"HO-3391": 1}'},
    }

    messages, _ = sent(
        {"role": "user", "content": "My policy number is HO-3391."},
        {"role": "assistant", "content": None, "tool_calls": [call]},
        {"role": "user", "content": [{"type": "text", "text": "HO-3391, and Niamh?"}]},
        {"role": "user", "content": "I am Niamh Zubiri"},
    )

    assert "HO-3391" not in json.dumps(messages)
    assert "Niamh" not in json.dumps(messages)


def test_short_name_that_is_also_a_word_only_goes_in_its_own_spelling() -> None:
    """Will's friends will still read "will"."""

    def will(text: str) -> list[Span]:
        """Finds the one name."""
        start = text.find("Will Okonkwo")
        return [Span(start=start, end=start + 12, kind="person")] if start >= 0 else []

    standins = StandIns(seed=b"chat 1")
    body: Body = {
        "messages": [
            {"role": "user", "content": "Will Okonkwo will call. WILL! okonkwo"}
        ]
    }

    [message] = messages_of(conceal(body, [will], standins))

    first, last = standins.names
    expected = f"{first} {last} will call. {first.upper()}! {last.lower()}"
    assert text_of(message) == expected


def test_names_the_api_needs_stay() -> None:
    """Roles, ids and tool names steer the API."""
    call: JsonValue = {
        "id": "call_8820417736",
        "type": "function",
        "function": {"name": "pay_8820417736", "arguments": "{}"},
    }

    messages, _ = sent(
        {"role": "assistant", "content": "account 8820417736", "tool_calls": [call]},
        {"role": "tool", "tool_call_id": "call_8820417736", "content": "ok"},
    )

    assert isinstance(messages[0], dict)
    assert isinstance(messages[1], dict)
    assert messages[0]["tool_calls"] == [call]
    assert messages[1]["tool_call_id"] == "call_8820417736"


def test_same_request_twice_gives_the_same_text() -> None:
    """Agents resend the whole chat each turn; the provider's cache needs it unchanged."""
    standins = StandIns(seed=b"chat 1")
    body: dict[str, JsonValue] = {
        "messages": [{"role": "user", "content": "account 8820417736"}]
    }

    assert conceal(body, [find], standins) == conceal(body, [find], standins)


def test_a_name_typed_in_small_letters_is_hidden_whole_and_alone() -> None:
    """Nobody types capitals in a chat."""
    # arrange
    text = "mister papadimitriou called. papadimitriou wants a refund"

    def person(page: str) -> list[Span]:
        return [Span(start=0, end=20, kind="person")] if page.startswith("m") else []

    body: Body = {"messages": [{"role": "user", "content": text}]}
    # act
    actual = json.dumps(conceal(body, [person], StandIns(seed=b"1")))
    # assert
    assert "papadimitriou" not in actual
    assert "mister" in actual


def test_a_number_the_model_takes_for_a_name_is_still_hidden() -> None:
    """The longer find wins, and a made-up name only replaces letters."""
    # arrange
    text = "CURP hegg560427mvzrrl04 for Niamh"

    def person(page: str) -> list[Span]:
        end = page.find(" for")
        return [Span(start=0, end=end, kind="person")] if end > 0 else []

    body: Body = {"messages": [{"role": "user", "content": text}]}
    # act
    actual = json.dumps(conceal(body, [find, person], StandIns(seed=b"1")))
    # assert
    assert "560427" not in actual


def test_what_a_number_is_called_stays() -> None:
    """The model writes an IBAN without the word, and then nothing would know it."""
    text = "To Niamh Zubiri, IBAN DE89 3704 0044 0532 0130 00."
    chat: Body = {"messages": [{"role": "user", "content": text}]}
    standins = StandIns(seed=b"chat 1")

    body = conceal(
        chat, [find, lambda _: [Span(start=3, end=21, kind="person")]], standins
    )

    assert ", IBAN " in text_of(messages_of(body)[0])
    assert "DE89 3704 0044 0532 0130 00" in standins.values.values()
