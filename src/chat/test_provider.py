"""The made-up provider the chat tests talk to."""

import json
from collections.abc import Iterator

import httpx
from fastapi.testclient import TestClient
from pydantic import JsonValue

from src.redaction.shorten import Shortener

EMAIL = "niamh.zubiri@post.example"
# Long enough for every test here
SHORTEN = Shortener(lambda _: [], [], 10_000)
ASK = f"Mail {EMAIL} that I'm late"


class Provider:
    """Plays the online model: keeps what it got, answers with what the test says."""

    def __init__(self) -> None:
        """Start without a request."""
        self.raw = ""
        self.write = "{email}"
        self.think = ""
        self.arguments: str | None = None
        self.status = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Answer in the shape that was asked for."""
        self.raw = request.content.decode()
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": "busy"}})
        body = json.loads(self.raw)
        user = next(m for m in reversed(body["messages"]) if m["role"] == "user")
        email = next((w for w in str(user["content"]).split() if "@" in w), "")
        text = self.write.replace("{email}", email)
        thought = self.think.replace("{email}", email)
        call = (self.arguments or "").replace("{email}", email)
        if not body.get("stream"):
            message: dict[str, JsonValue] = {"role": "assistant", "content": text}
            if thought:
                message["reasoning_content"] = thought
            if call:
                message["tool_calls"] = [_call(call)]
            return httpx.Response(
                200, json={"id": "1", "choices": [{"index": 0, "message": message}]}
            )
        return httpx.Response(200, content=b"".join(_chunks(thought, text, call)))


def _call(arguments: str) -> JsonValue:
    function: JsonValue = {"name": "send", "arguments": arguments}
    return {"id": "c1", "type": "function", "function": function}


def _chunks(thought: str, text: str, call: str) -> Iterator[bytes]:
    deltas: list[JsonValue] = [{"role": "assistant", "content": ""}]
    deltas += [
        {"reasoning_content": thought[at : at + 3]} for at in range(0, len(thought), 3)
    ]
    deltas += [{"content": text[at : at + 3]} for at in range(0, len(text), 3)]
    if call:
        deltas.append(
            {
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "send", "arguments": ""},
                    }
                ]
            }
        )
        deltas += [
            {"tool_calls": [{"index": 0, "function": {"arguments": call[at : at + 5]}}]}
            for at in range(0, len(call), 5)
        ]
    yield b": keep-alive\n\n"
    for delta in deltas:
        yield _event({"choices": [{"index": 0, "delta": delta, "finish_reason": None}]})
    reason = "tool_calls" if call else "stop"
    yield _event({"choices": [{"index": 0, "delta": {}, "finish_reason": reason}]})
    yield _event({"choices": [], "usage": {"total_tokens": 9}})
    yield b"data: [DONE]\n\n"


def _event(chunk: JsonValue) -> bytes:
    return f"data: {json.dumps(chunk)}\n\n".encode()


def ask(
    agent: TestClient, content: JsonValue = ASK, **fields: JsonValue
) -> tuple[int, str]:
    """One turn, as an agent sends it: status and body."""
    body = {
        "model": "default",
        "messages": [{"role": "user", "content": content}],
        **fields,
    }
    answer = agent.post(
        "/v1/chat/completions", json=body, headers={"session_id": "chat 1"}
    )
    return answer.status_code, answer.text
