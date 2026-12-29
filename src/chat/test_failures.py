"""When something breaks: nothing leaks, and the agent hears about it."""

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from src.app import connect, create_app
from src.chat.test_provider import SHORTEN, ASK, EMAIL, Provider, ask
from src.config import load_config
from src.redaction.rules import find
from src.redaction.text import Span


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
    return TestClient(create_app(client, "big-model", [find], SHORTEN))


@pytest.mark.parametrize("stream", [True, False])
def test_a_crash_leaves_no_chat_text_in_the_log(
    provider: Provider, caplog: pytest.LogCaptureFixture, stream: bool
) -> None:
    """Logs are kept, and other people read them."""

    def broken(text: str) -> list[Span]:
        raise ValueError(text)

    client = httpx.Client(
        base_url="http://provider/v1", transport=httpx.MockTransport(provider)
    )
    status, answer = ask(
        TestClient(create_app(client, "m", [broken], SHORTEN)), ASK, stream=stream
    )

    assert status == 500
    assert "ValueError" in caplog.text
    assert EMAIL not in caplog.text + answer
    assert provider.raw == ""


@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("arguments", ['{"to": "a\\q"}', '{"to": "{email}'])
def test_broken_arguments_are_a_stopped_call(
    agent: TestClient,
    provider: Provider,
    caplog: pytest.LogCaptureFixture,
    arguments: str,
    stream: bool,
) -> None:
    """Models write broken JSON sometimes, and get cut off. The log says which check it was, and no value."""
    provider.arguments = arguments

    status, answer = ask(agent, stream=stream)

    assert status == 200
    assert "I stopped here" in answer
    assert "tool_calls" not in answer
    assert "UnrestorableError" in caplog.text
    assert EMAIL not in caplog.text


@pytest.mark.parametrize("stream", [True, False])
def test_a_made_up_code_in_the_thinking_stops_nothing(
    agent: TestClient, provider: Provider, stream: bool
) -> None:
    """It was about to send the right mail. The code goes, or it could stand for a real address later."""
    # arrange
    provider.think = "ADDRESS_11 or {email}? The mail address."
    provider.arguments = '{"to": "{email}"}'
    # act
    _, answer = ask(agent, stream=stream)
    # assert
    assert "I stopped here" not in answer
    assert "ADDRESS_11" not in answer
    assert "tool_calls" in answer


@pytest.mark.parametrize("stream", [True, False])
def test_a_made_up_code_in_a_call_still_stops_it(
    agent: TestClient, provider: Provider, stream: bool
) -> None:
    """No taxi to ADDRESS_11."""
    # arrange
    provider.think = "So ADDRESS_11."
    provider.arguments = '{"to": "ADDRESS_11"}'
    # act
    _, answer = ask(agent, stream=stream)
    # assert
    assert "I stopped here" in answer
    assert "tool_calls" not in answer


def test_half_an_emoji_in_a_tool_result_is_fine(
    agent: TestClient, provider: Provider
) -> None:
    """Tools cut text in the middle of one."""
    provider.write = "ok"

    texts = (json.dumps({"note": f"{EMAIL} \ud83d"}), f"{EMAIL} \ud83d")
    packed, plain = (
        agent.post(
            "/v1/chat/completions",
            content=json.dumps({"messages": [{"role": "user", "content": text}]}),
            headers={"Content-Type": "application/json"},
        ).status_code
        for text in texts
    )

    assert (packed, plain) == (200, 200)
    assert EMAIL not in provider.raw


def test_a_home_without_a_key_still_starts(tmp_path: Path) -> None:
    """The key may come later; until then an agent should hear why nothing works."""
    config = load_config().model_copy(update={"provider_key_file": tmp_path / "none"})
    agent = TestClient(create_app(connect(config), "m", [find], SHORTEN))

    status, answer = ask(agent)

    assert agent.get("/healthz").status_code == 200
    assert status == 503
    assert "no provider key" in answer
