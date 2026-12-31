"""Complete requests as OpenClaw really sends them, through the real name model. Run with `uv run poe openclaw`."""

import json
from pathlib import Path

import pytest
from pydantic import JsonValue

from src.app import load_detectors
from src.chat.request import prepare
from src.config import load_config

REQUESTS = Path(__file__).with_name("requests.jsonl").read_text().splitlines()
OWNER = "Marrowby"
# Reason: examples in tool descriptions, and the container's id. Restored if an answer repeats them
HARMLESS = {"300000}", "300000", "git@github.com", "s3.example.com", "c31148fdfb50"}
THOUGHT: JsonValue = {
    "role": "assistant",
    "content": "Done.",
    "reasoning_content": "I'll call wger__get_blood_pressure_history first.",
}


@pytest.mark.parametrize("line", REQUESTS, ids=["Mercury", "Vulcan", "Minerva"])
def test_only_personal_values_are_swapped(line: str, tmp_path: Path) -> None:
    """OpenClaw's timestamps, notes and tool names have to arrive as they were sent."""
    # arrange
    body = json.loads(line)
    ours = tmp_path / "AGENTS.md"
    prompt = body["messages"][0]["content"].splitlines()
    ours.write_text("\n".join(text for text in prompt if OWNER not in text))
    config = load_config().model_copy(update={"public_prompts": [ours]})
    body["messages"].append(THOUGHT)
    # act
    sent = prepare(body, "model", *load_detectors(config), seed=b"chat 1")
    # assert
    swapped = {*sent.standins.values.values(), *sent.standins.names.values()}
    personal = {OWNER, "Zubiri", "+1 322 555 0131"}
    assert swapped - HARMLESS == {value for value in personal if value in line}
