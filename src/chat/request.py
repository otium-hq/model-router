"""Turns an agent's request into the one that may leave the home."""

import json
from collections.abc import Sequence
from typing import Final

from pydantic import BaseModel, ConfigDict, JsonValue, TypeAdapter

from src.redaction.conceal import Body, Detector, conceal
from src.redaction.shorten import Shortener
from src.redaction.standins import StandIns
from src.redaction.walk import Piece, walk

# Reason: a list of what may go, so a new field like `user` or `metadata` can't leak by itself
SENT_FIELDS: Final = frozenset(
    {
        "messages",
        "tools",
        "response_format",
        "tool_choice",
        "parallel_tool_calls",
        "stream",
        "stream_options",
        "temperature",
        "top_p",
        "max_tokens",
        "max_completion_tokens",
        "reasoning_effort",
        "frequency_penalty",
        "presence_penalty",
        "seed",
        "n",
    }
)
BODY: Final[TypeAdapter[Body]] = TypeAdapter(Body)
LEFT_OUT: Final = (
    "[A picture or file was here. It stays in the home, so you can't see it.]"
)


class Outgoing(BaseModel):
    """What the provider gets, and what's needed to undo it in the reply."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    body: Body
    standins: StandIns
    text: str  # everything the model can read in it


def _only_text(content: JsonValue) -> JsonValue:
    """Nothing here can look inside a picture, sound or file."""
    if not isinstance(content, list):
        return content
    return [
        (
            part
            if isinstance(part, dict) and part.get("type") == "text"
            else {"type": "text", "text": LEFT_OUT}
        )
        for part in content
    ]


def _sendable(message: JsonValue) -> JsonValue:
    if not isinstance(message, dict):
        return message
    # Reason: `name` is who's talking
    kept = {key: value for key, value in message.items() if key != "name"}
    return kept | (
        {"content": _only_text(kept["content"])} if "content" in kept else {}
    )


def _whole_characters(body: Body) -> Body:
    """Half an emoji becomes a question mark, or nothing could read or send the text."""
    text = json.dumps(body, ensure_ascii=False)
    return BODY.validate_json(
        text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    )


def as_it_is(body: Body, model: str) -> Body:
    """The request for a model in the home: real values, pictures and all."""
    return _whole_characters(body) | {"model": model}


def _readable(body: Body) -> str:
    texts: list[str] = []

    def note(piece: Piece) -> str:
        texts.append(piece.text)
        return piece.text

    for key in ("messages", "tools"):
        walk(body.get(key), note)
    return "\n".join(texts)


def prepare(
    body: Body,
    model: str,
    detectors: Sequence[Detector],
    shorten: Shortener,
    seed: bytes,
) -> Outgoing:
    """Hide everything personal in a request.

    Args:
        body: The agent's chat completions request
        model: The provider's name for the model
        detectors: Each finds the spans to hide in a text
        shorten: Leaves out the end of a very long message
        seed: Secret, one per chat

    Returns:
        The request to send, with its stand-ins

    """
    kept = _whole_characters(
        {key: value for key, value in body.items() if key in SENT_FIELDS}
    )
    messages = kept.get("messages")
    if isinstance(messages, list):
        kept["messages"] = [
            shorten(message) if isinstance(message, dict) else message
            for message in map(_sendable, messages)
        ]
    standins = StandIns(seed)
    hidden = conceal(kept, detectors, standins)
    return Outgoing(
        body=hidden | {"model": model}, standins=standins, text=_readable(hidden)
    )
