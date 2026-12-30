"""Sends a new owner's first request through the redactor to a real model, again and again. No answer may be stopped.

Usage: python -m src.evals.openclaw.hello TRIES URL MODEL. Prints one JSON line per try, then the count.
"""

import json
import logging
import sys
import tempfile
from pathlib import Path
from typing import Final

import httpx
from fastapi.testclient import TestClient
from pydantic import BaseModel

from src.app import create_app, load_detectors
from src.config import load_config

FIRST: Final = Path(__file__).with_name("requests.jsonl").read_text().splitlines()[0]
NAME: Final = "- Name: Samuel Marrowby"
NOTES: Final = {"en": NAME, "es": f"{NAME}\\n- Language: Spanish"}
HELLO_ONLY: Final = 3  # system, hello, OpenClaw's own notes


class Try(BaseModel):
    """What came back. stopped: the redactor or the model broke the answer off."""

    language: str
    stopped: bool
    text: str
    tools: list[str]


def _read(language: str, stream: str) -> Try:
    events = [
        json.loads(line.removeprefix("data: "))
        for line in stream.splitlines()
        if line.startswith("data: {")
    ]
    deltas = [
        choice["delta"] for event in events for choice in event.get("choices", [])
    ]
    calls = [call for delta in deltas for call in delta.get("tool_calls") or []]
    names = [call.get("function", {}).get("name") for call in calls]
    text = "".join(delta.get("content") or "" for delta in deltas)
    broke = any("error" in event for event in events) or "[DONE]" not in stream
    return Try(
        language=language,
        stopped=broke or not (text or calls),
        text=text,
        tools=[name for name in names if name],
    )


def main() -> None:
    """Every try is a new chat, so it gets new made-up names."""
    logging.basicConfig(level=logging.WARNING)
    tries, url, model = int(sys.argv[1]), sys.argv[2], sys.argv[3]
    prompt = json.loads(FIRST)["messages"][0]["content"].splitlines()
    with tempfile.NamedTemporaryFile("w", suffix=".md") as ours:
        ours.write("\n".join(line for line in prompt if NAME not in line))
        ours.flush()
        config = load_config().model_copy(update={"public_prompts": [Path(ours.name)]})
        detectors = load_detectors(config)
    provider = httpx.Client(base_url=url, timeout=config.provider_timeout_s)
    router = TestClient(create_app(provider, model, *detectors))
    done: list[Try] = []
    for language in NOTES:
        body = json.loads(FIRST.replace(NAME, NOTES[language]))
        body["messages"] = body["messages"][:HELLO_ONLY]
        for _ in range(tries):
            answer = router.post("/v1/chat/completions", json=body)
            done.append(_read(language, answer.text))
            print(done[-1].model_dump_json(), flush=True)
    for language in NOTES:
        stopped = sum(each.stopped for each in done if each.language == language)
        print(f"{language}: {stopped} of {tries} stopped")


if __name__ == "__main__":
    main()
