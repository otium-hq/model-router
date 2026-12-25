"""A model in the home gets everything as it is, any other one never does."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import JsonValue

from src.app import create_app
from src.chat.test_provider import ASK, EMAIL, SHORTEN, Provider, ask
from src.config import Config
from src.redaction.rules import find


def _agent(provider: Provider, **setting: bool) -> TestClient:
    client = httpx.Client(
        base_url="http://model/v1", transport=httpx.MockTransport(provider)
    )
    return TestClient(create_app(client, "a-model", [find], SHORTEN, **setting))


def test_a_model_in_the_home_gets_the_whole_request_as_it_is() -> None:
    """Nothing leaves the home, and a made-up value could end up in a payment."""
    # arrange
    provider = Provider()
    picture: JsonValue = {"type": "image_url", "image_url": {"url": "data:,x"}}
    content: JsonValue = [{"type": "text", "text": ASK + " 😀"}, picture]
    # act
    status, _ = ask(_agent(provider, in_home=True), content, top_k=5)
    # assert
    expected = {
        "model": "a-model",
        "messages": [{"role": "user", "content": content}],
        "top_k": 5,
    }
    assert (status, json.loads(provider.raw)) == (200, expected)


@pytest.mark.parametrize("stream", [True, False])
def test_the_agent_gets_the_answer_of_a_model_in_the_home_as_it_is(
    stream: bool,
) -> None:
    """The guard would stop an address the model worked out itself."""
    # arrange
    provider = Provider()
    provider.write = "Mailing ida@post.example"
    provider.arguments = '{"to": "ida@post.example"}'
    # act
    status, answer = ask(_agent(provider, in_home=True), stream=stream)
    # assert
    told = httpx.Client(transport=httpx.MockTransport(provider)).post(
        "http://model/v1", content=provider.raw
    )
    assert (status, answer) == (200, told.text)


def test_without_the_setting_everything_is_hidden() -> None:
    """Forgetting it must be harmless."""
    provider = Provider()
    ask(_agent(provider))
    assert EMAIL not in provider.raw
    assert Config.model_fields["in_home"].default is False


def test_a_chat_that_moves_to_an_online_model_leaks_nothing_from_before() -> None:
    """The home model saw and wrote real values, and all of it is sent again."""
    # arrange
    home, online = Provider(), Provider()
    home.write = "Shall I mail {email}?"
    home.arguments = '{"to": "{email}"}'
    _, answer = ask(_agent(home, in_home=True))
    said = json.loads(answer)["choices"][0]["message"]
    chat: JsonValue = [
        {"role": "user", "content": ASK},
        said | {"reasoning_content": f"{EMAIL} it is"},
        {"role": "tool", "tool_call_id": "c1", "content": f"sent to {EMAIL}"},
        {"role": "user", "content": "Thanks"},
    ]
    # act
    status, _ = ask(_agent(online), messages=chat)
    # assert
    assert EMAIL in answer
    assert (status, EMAIL in online.raw, "niamh" in online.raw) == (200, False, False)
