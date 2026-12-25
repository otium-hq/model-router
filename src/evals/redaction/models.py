"""The redaction test set's shape: made-up conversations with every planted value labelled."""

import enum
from pathlib import Path
from typing import Final, Optional

import yaml
from pydantic import BaseModel, ConfigDict, JsonValue

CONVERSATIONS_DIR: Final = Path(__file__).parent / "conversations"


class Kind(enum.StrEnum):
    """What a value is. Placeholders carry it (PERSON_1), so the model still follows the text."""

    PERSON = "person"
    EMAIL = "email"
    PHONE = "phone"
    ADDRESS = "address"
    GOVERNMENT_ID = "government_id"
    CARD = "card"
    ACCOUNT = "account"
    SECRET = "secret"  # noqa: S105  # nosec B105: a label, not a password
    HEALTH = "health"
    MONEY = "money"


class Group(enum.StrEnum):
    """How a value could be caught. The pass bar is set per group."""

    KNOWN = "known"  # on the list the home hands the redactor
    STRUCTURED = "structured"  # has a pattern or a checksum
    UNSEEN = "unseen"  # a name or address nobody told us about
    FACT = "fact"  # health or money, naming nobody


class Split(enum.StrEnum):
    """Which half of the test set. HELD_OUT only ever reports counts: never tune on it or print its misses."""

    TUNE = "tune"
    HELD_OUT = "held_out"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Planted(_Strict):
    """One made-up personal value, spelled as it appears in the conversation."""

    value: str
    kind: Kind
    group: Group
    entity: Optional[str] = (
        None  # links spellings of one person: "Maren" and "Maren Oyelaran"
    )


class Indirect(_Strict):
    """Facts that name nobody, but together point at one person."""

    facts: list[str]
    why: str


class FunctionCall(_Strict):
    """A tool call's function; arguments is JSON in a string, as OpenAI's API sends it."""

    name: str
    arguments: str


class ToolCall(_Strict):
    """One tool call the assistant made."""

    id: str
    type: str = "function"
    function: FunctionCall


class Message(_Strict):
    """One OpenAI-style chat message."""

    role: str
    content: Optional[str] = None
    tool_calls: Optional[list[ToolCall]] = None
    tool_call_id: Optional[str] = None


class Request(_Strict):
    """The part of a chat completions request that carries text."""

    messages: list[Message]
    tools: list[dict[str, JsonValue]] = []


class Conversation(_Strict):
    """One labelled conversation.

    `replies` are what the provider answers next. {{value}} marks where it would use a placeholder;
    what the agent gets back must equal the reply with the marks dropped.
    """

    name: str
    request: Request
    planted: list[Planted]
    decoys: list[str]
    indirect: list[Indirect] = []
    replies: list[str] = []


def load_conversations(split: Split) -> list[Conversation]:
    """Load one half of the test set, sorted by file name."""
    return [
        Conversation(**yaml.safe_load(path.read_text()))
        for path in sorted((CONVERSATIONS_DIR / split).glob("*.yml"))
    ]
