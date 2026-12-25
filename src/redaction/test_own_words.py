"""What's found only in the model's thinking and tool calls."""

import json

import pytest
from pydantic import JsonValue

from src.redaction.conceal import Detector, conceal
from src.redaction.restore import restore_call
from src.redaction.standins import StandIns
from src.redaction.text import Span

NUMBER = "88204417"
MAIL = f"Invoice {NUMBER}: 74 euros"


def _after(word: str) -> list[Detector]:
    """A finder that only sees the number next to this word."""

    def find(text: str) -> list[Span]:
        start = text.find(NUMBER)
        if start < 0 or word not in text:
            return []
        return [Span(start=start, end=start + len(NUMBER), kind="account")]

    return [find]


def _call(arguments: dict[str, JsonValue]) -> JsonValue:
    function: JsonValue = {"name": "pay", "arguments": json.dumps(arguments)}
    return {"id": "c1", "type": "function", "function": function}


def _hide(messages: list[JsonValue], word: str) -> tuple[list[JsonValue], StandIns]:
    standins = StandIns(b"chat 1")
    body = conceal({"messages": messages}, _after(word), standins)
    assert isinstance(body["messages"], list)
    return body["messages"], standins


def test_a_reference_in_the_thinking_never_becomes_another_number() -> None:
    """The model paid with the made-up one, and nobody noticed."""
    # arrange
    mail: JsonValue = {"role": "user", "content": MAIL}
    thinking = f"Reference: {NUMBER} ? Probably."
    thought: JsonValue = {
        "role": "assistant",
        "content": "One moment.",
        "reasoning_content": thinking,
    }
    answer: JsonValue = {"role": "tool", "tool_call_id": "c1", "content": MAIL}
    # act
    sent, standins = _hide([mail, thought, answer], "Reference")
    # assert
    coded = thought | {"reasoning_content": "Reference: ACCOUNT_1 ? Probably."}
    assert sent == [mail, coded, answer]
    paid = restore_call('{"reference": "ACCOUNT_1"}', standins)
    assert json.loads(paid) == {"reference": NUMBER}


def test_a_number_found_in_the_chat_is_the_same_in_the_models_own_words() -> None:
    """With two stand-ins for one account, the model would take it for two accounts."""
    # arrange
    mail: JsonValue = {"role": "user", "content": MAIL}
    said: JsonValue = {
        "role": "assistant",
        "reasoning_content": f"Hm, {NUMBER}.",
        "tool_calls": [_call({"reference": NUMBER})],
    }
    # act
    sent, standins = _hide([mail, said], "Invoice")
    # assert
    [stand_in] = [
        made_up for made_up, real in standins.values.items() if real == NUMBER
    ]
    assert NUMBER not in json.dumps(sent)
    assert json.dumps(sent).count(stand_in) == 3


@pytest.mark.parametrize("where", ["reasoning_content", "tool_calls"])
def test_what_only_the_home_model_wrote_stays_hidden_from_an_online_one(
    where: str,
) -> None:
    """It read the number in a picture, which an online model never gets."""
    # arrange
    words: JsonValue = f"Photo: {NUMBER}"
    if where == "tool_calls":
        words = [_call({"Photo": NUMBER})]
    later: JsonValue = {"role": "assistant", "reasoning_content": f"So {NUMBER}."}
    # act
    sent, _ = _hide([{"role": "assistant", where: words}, later], "Photo")
    # assert
    assert NUMBER not in json.dumps(sent)
