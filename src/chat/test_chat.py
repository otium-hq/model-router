import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import JsonValue

from src.app import create_app
from src.chat.reply import Completion, Message
from src.chat.test_provider import ASK, EMAIL, SHORTEN, Provider, ask
from src.redaction.rules import find
from src.redaction.text import Span


def people(text: str) -> list[Span]:
    """Stands in for the model that finds names."""
    start = text.find("Niamh Zubiri")
    return [Span(start=start, end=start + 12, kind="person")] if start >= 0 else []


@pytest.fixture
def provider() -> Provider:
    """One per test."""
    return Provider()


@pytest.fixture
def agent(provider: Provider) -> TestClient:
    """Our server, with the made-up provider behind it."""
    client = httpx.Client(
        base_url="http://provider/v1", transport=httpx.MockTransport(provider)
    )
    return TestClient(create_app(client, "big-model", [find, people], SHORTEN))


def streamed(answer: str) -> Message:
    """A stream put back together. The role holds how it ended."""
    lines = [line[6:] for line in answer.splitlines() if line]
    assert lines.pop() == "[DONE]"
    chunks = [Completion.model_validate_json(line) for line in lines]
    choices = [choice for chunk in chunks for choice in chunk.choices]
    deltas = [choice.delta for choice in choices if choice.delta is not None]
    return Message(
        role=choices[-1].finish_reason,
        content="".join(delta.content or "" for delta in deltas),
        tool_calls=[call for delta in deltas for call in delta.tool_calls or []],
    )


def test_the_provider_sees_a_made_up_address_and_the_agent_the_real_one(
    agent: TestClient, provider: Provider
) -> None:
    """The whole point."""
    provider.write = "Mailed {email} for you."
    _, answer = ask(agent)

    assert EMAIL not in provider.raw
    assert json.loads(provider.raw)["model"] == "big-model"
    text = json.loads(answer)["choices"][0]["message"]["content"]
    assert text == f"Mailed {EMAIL} for you."


def test_a_streamed_tool_call_gets_the_real_address(
    agent: TestClient, provider: Provider
) -> None:
    """The mail has to go to a real person."""
    provider.write = "Mailing {email} now."
    provider.arguments = '{"to": "{email}", "body": "late"}'

    whole = streamed(ask(agent, stream=True)[1])

    assert whole.content == f"Mailing {EMAIL} now."
    calls = whole.tool_calls or []
    assert [call.function.arguments for call in calls] == [
        json.dumps({"to": EMAIL, "body": "late"})
    ]
    assert whole.role == "tool_calls"


@pytest.mark.parametrize("stream", [True, False])
def test_a_call_to_an_invented_address_never_reaches_the_agent(
    agent: TestClient, provider: Provider, stream: bool
) -> None:
    """Mail to a stranger can't be taken back."""
    provider.write = "On it."
    provider.arguments = '{"to": "someone.else@post.example"}'

    _, answer = ask(agent, stream=stream)

    assert "someone.else" not in answer
    assert "tool_calls" not in answer
    assert "I stopped here" in answer


def test_only_listed_fields_and_text_leave(
    agent: TestClient, provider: Provider
) -> None:
    """Nobody can look for a name in a photo here."""
    content: JsonValue = [
        {"type": "text", "text": "what is this"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,PHOTO"}},
    ]

    ask(agent, content, user="home-7", metadata={"home": "home-7"})

    assert "PHOTO" not in provider.raw
    assert "home-7" not in provider.raw
    assert "what is this" in provider.raw


def test_a_made_up_value_lasts_one_chat(agent: TestClient, provider: Provider) -> None:
    """The same address in another chat gets another stand-in."""
    seen = []
    for chat in ("a:0", "a:1", "b:0"):
        body = {"messages": [{"role": "user", "content": ASK}]}
        agent.post("/v1/chat/completions", json=body, headers={"session_id": chat})
        seen.append(provider.raw)

    assert seen[0] == seen[1]
    assert seen[0] != seen[2]


def test_a_provider_error_keeps_its_status(
    agent: TestClient, provider: Provider
) -> None:
    """The agent decides on its own whether to wait or switch models."""
    provider.status = 429

    assert ask(agent, stream=True)[0] == 429
