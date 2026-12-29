"""Puts the real values back into a provider's reply, whole or streamed."""

import logging
from typing import Final, Optional

from pydantic import BaseModel, ConfigDict

from src.chat.request import Outgoing
from src.redaction.guard import UnseenValueError, check_call
from src.redaction.restore import (
    StreamRestorer,
    UnrestorableError,
    restore_call,
    restore_text,
)
from src.redaction.shell import UnsafeSpotError
from src.redaction.walk import is_packed

logger = logging.getLogger(__name__)

THINKING: Final = ("reasoning", "reasoning_content")
TEXT_FIELDS: Final = (*THINKING, "refusal", "content")
STOPS: Final = (UnrestorableError, UnsafeSpotError, UnseenValueError)
STOPPED: Final = (
    "\n\n[I stopped here: the next step used a personal detail that doesn't match a real one. That step wasn't done, but earlier ones may be. Please check before you ask again.]"
)


class FunctionCall(BaseModel):
    """What to run. Arguments is JSON in a string."""

    model_config = ConfigDict(extra="allow")

    name: Optional[str] = None
    arguments: Optional[str] = None


class ToolCall(BaseModel):
    """A tool call, or in a stream a part of one."""

    model_config = ConfigDict(extra="allow")

    index: Optional[int] = None
    function: FunctionCall = FunctionCall()


class Message(BaseModel):
    """What the model says. Fields we can't restore are dropped."""

    role: Optional[str] = None
    content: Optional[str] = None
    reasoning: Optional[str] = None
    reasoning_content: Optional[str] = None
    refusal: Optional[str] = None
    tool_calls: Optional[list[ToolCall]] = None


class Choice(BaseModel):
    """One answer: a message when whole, a delta when streamed."""

    index: int = 0
    message: Optional[Message] = None
    delta: Optional[Message] = None
    finish_reason: Optional[str] = None


class Completion(BaseModel):
    """A reply, or one chunk of it."""

    model_config = ConfigDict(extra="allow")

    choices: list[Choice] = []


def _log(stop: Exception) -> None:
    # Reason: only the check's name, because its message may quote what the model wrote
    logger.warning("stopped an answer: %s", type(stop).__name__)


def _restore_calls(calls: list[ToolCall], outgoing: Outgoing) -> list[ToolCall]:
    """Check each call as the model wrote it, then fill in the real values."""
    restored: list[ToolCall] = []
    for call in calls:
        arguments = call.function.arguments or ""
        if arguments and not is_packed(arguments):
            raise UnrestorableError("the arguments aren't JSON")
        check_call(arguments, outgoing.text, outgoing.standins.kinds)
        real = restore_call(arguments, outgoing.standins)
        function = call.function.model_copy(update={"arguments": real})
        restored.append(call.model_copy(update={"function": function}))
    return restored


def restore_choice(choice: Choice, outgoing: Outgoing) -> Choice:
    """Restore a whole answer. If a check fails, no tool call is left in it."""
    message = choice.message or Message()
    texts: dict[str, str] = {}
    try:
        for field in TEXT_FIELDS:
            if (text := getattr(message, field)) is not None:
                texts[field] = restore_text(text, outgoing.standins, field in THINKING)
        if message.tool_calls is not None:
            calls = _restore_calls(message.tool_calls, outgoing)
            return choice.model_copy(
                update={
                    "message": message.model_copy(update=texts | {"tool_calls": calls})
                }
            )
    except STOPS as stop:
        _log(stop)
        content = (texts.get("content", "") + STOPPED).strip()
        stopped = Message(role=message.role, content=content)
        return Choice(index=choice.index, message=stopped, finish_reason="stop")
    return choice.model_copy(update={"message": message.model_copy(update=texts)})


class ChoiceStream:
    """Restores one answer while it streams. Tool calls come out whole, at the end."""

    def __init__(self, outgoing: Outgoing) -> None:
        """Start at the first chunk."""
        self._outgoing = outgoing
        self._texts = {
            field: StreamRestorer(outgoing.standins, field in THINKING)
            for field in TEXT_FIELDS
        }
        self._calls: dict[int, ToolCall] = {}
        self._stopped = False

    def feed(self, choice: Choice) -> list[Choice]:
        """Return what the agent may see now."""
        if self._stopped:
            return []
        delta = choice.delta or Message()
        for position, part in enumerate(
            [] if delta.tool_calls is None else delta.tool_calls
        ):
            self._collect(part, position)
        out = Message(role=delta.role) if delta.role is not None else Message()
        try:
            for field in TEXT_FIELDS:
                if (text := getattr(delta, field)) is not None:
                    setattr(out, field, self._texts[field].feed(text))
            if choice.finish_reason is None:
                return [Choice(index=choice.index, delta=out)]
            self._finish(out)
        except STOPS as stop:
            _log(stop)
            self._stopped = True
            stopped = Message(content=STOPPED)
            return [
                Choice(index=choice.index, delta=stopped),
                Choice(index=choice.index, delta=Message(), finish_reason="stop"),
            ]
        return [
            Choice(index=choice.index, delta=out),
            Choice(
                index=choice.index, delta=Message(), finish_reason=choice.finish_reason
            ),
        ]

    def _finish(self, out: Message) -> None:
        for field in TEXT_FIELDS:
            if rest := self._texts[field].finish():
                setattr(out, field, (getattr(out, field) or "") + rest)
        if self._calls:
            calls = [self._calls[index] for index in sorted(self._calls)]
            out.tool_calls = _restore_calls(calls, self._outgoing)

    def _collect(self, part: ToolCall, position: int) -> None:
        index = position if part.index is None else part.index
        if index not in self._calls:
            self._calls[index] = part.model_copy(update={"index": index}, deep=True)
            return
        function = self._calls[index].function
        function.arguments = (function.arguments or "") + (
            part.function.arguments or ""
        )
