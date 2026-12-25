"""Leaves out the end of a very long text. Reason: looking for names takes time per token, and one page could hold a chat for minutes."""

from collections.abc import Callable, Sequence
from functools import lru_cache
from typing import Final

from pydantic import JsonValue

from src.redaction.conceal import Body, Detector, lay_out
from src.redaction.people import Token
from src.redaction.text import Span
from src.redaction.walk import is_packed

# Reason: the system prompt is the home's own, and half of one would break the agent unnoticed
SHORTENED: Final = frozenset({"user", "tool", "function"})
# Looked at on both sides of the cut, in tokens
NEAR: Final = 500
# How far back a space may be, to not cut a word
WORD: Final = 200
KEPT_TEXTS: Final = 256
# Of what a person sent, one part in this many is its end
END_SHARE: Final = 10


def _is_covered(text: str, span: Span, others: list[Span]) -> bool:
    return all(
        text[i].isspace() or any(other.start <= i < other.end for other in others)
        for i in range(span.start, span.end)
    )


def _with_text(part: JsonValue, text: str) -> JsonValue:
    return part | {"text": text} if isinstance(part, dict) else part


def _rounded(count: int) -> str:
    """Down, so nothing is skipped. Reason: 18412 next to the word "code" would be hidden."""
    return str(count) if count < 1000 else f"{count // 100 / 10}k"


class Shortener:
    """Cuts what a tool or a person sent to a number of tokens, never through a value."""

    def __init__(
        self,
        tokenize: Callable[[str], list[Token]],
        detectors: Sequence[Detector],
        limit: int,
    ) -> None:
        """Set up.

        Args:
            tokenize: The name model's own, since its tokens cost the time
            detectors: Each finds the spans to hide in a text
            limit: The most tokens one message may have

        """
        self._tokenize = tokenize
        self._detectors = detectors
        self._limit = limit
        # Reason: every turn sends the whole chat again
        self._shorten = lru_cache(maxsize=KEPT_TEXTS)(self._cut_text)

    def __call__(self, message: Body) -> Body:
        """Return the message, with a note where text was left out if it's too long."""
        if message.get("role") not in SHORTENED:
            return message
        content = message.get("content")
        # Reason: a tool can be asked for the rest, a person's text has none to get
        ends = message.get("role") == "user"
        if isinstance(content, str):
            return message | {"content": self._shorten(content, self._limit, ends)[0]}
        if not isinstance(content, list):
            return message
        parts, left = list(content), self._limit
        texts = {
            i: str(part["text"])
            for i, part in enumerate(content)
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        }
        # Reason: shortest first, so the question after a long page isn't what gets cut
        for done, i in enumerate(sorted(texts, key=lambda i: len(texts[i]))):
            text, used = self._shorten(texts[i], left // (len(texts) - done), ends)
            left -= used
            parts[i] = _with_text(parts[i], text)
        return message | {"content": parts}

    def _cut_text(self, text: str, limit: int, ends: bool) -> tuple[str, int]:
        """The text, its beginning, or its two ends, and how many tokens that took."""
        # Reason: cut JSON doesn't open any more, so it goes out the way the detectors read it
        flat = lay_out(text).text if is_packed(text) else text
        tokens = self._tokenize(flat)
        if len(tokens) <= limit:
            return text, len(tokens)
        last = limit // END_SHARE if ends else 0
        cut = self._safe_cut(flat, tokens, limit - last)
        kept, size = _rounded(cut * len(text) // len(flat)), _rounded(len(text))
        if not ends:
            line = _rounded(flat.count("\n", 0, cut) + 1)
            note = (
                f"[Cut here: only the first {kept} of {size} characters of this text are above."
                f" What you need may be in the rest. Read on from character {kept} or line {line},"
                " counted from where this text starts."
                " If no tool can do that, say that you only saw the beginning.]"
            )
            return f"{flat[:cut].rstrip()}\n\n{note}", limit
        end = self._safe_start(flat, tokens, len(tokens) - last) if last else len(flat)
        note = (
            f"[The middle was left out: this is the first {kept} and the end of {size} characters."
            " You haven't read all of it, so say that. If it matters, ask for the text as a file.]"
        )
        return f"{flat[:cut].rstrip()}\n\n{note}\n\n{flat[end:].lstrip()}", limit

    def _find(self, text: str) -> list[Span]:
        return [span for detect in self._detectors for span in detect(text)]

    def _unsafe(self, near: str, values: list[Span], kept: slice) -> list[Span]:
        """The values that would go out in part, or not be recognised, if only this were kept."""
        first, end, _ = kept.indices(len(near))
        found = [
            span.model_copy(
                update={"start": span.start + first, "end": span.end + first}
            )
            for span in self._find(near[kept])
        ]
        return [
            value
            for value in values
            if value.start < end
            and value.end > first
            and (
                value.start < first
                or value.end > end
                or not _is_covered(near, value, found)
            )
        ]

    def _safe_cut(self, text: str, tokens: list[Token], limit: int) -> int:
        """Move the cut back until it goes through no value, and takes no value's label away."""
        start = tokens[max(0, limit - NEAR)].start
        near = text[start : tokens[min(len(tokens), limit + NEAR) - 1].end]
        cut = tokens[limit].start - start
        space = max(near.rfind(mark, max(0, cut - WORD), cut) for mark in " \n")
        cut = space + 1 if space >= 0 else cut
        values = self._find(near)
        while cut > 0 and (unsafe := self._unsafe(near, values, slice(0, cut))):
            cut = min(value.start for value in unsafe)
        return start + cut

    def _safe_start(self, text: str, tokens: list[Token], first: int) -> int:
        """The same for where the kept end starts, moving it on."""
        start = tokens[max(0, first - NEAR)].start
        near = text[start : tokens[min(len(tokens), first + NEAR) - 1].end]
        cut = tokens[first].start - start
        spaces = [near.find(mark, max(0, cut - 1), cut + WORD) for mark in " \n"]
        cut = min((space + 1 for space in spaces if space >= 0), default=cut)
        values = self._find(near)
        while unsafe := self._unsafe(near, values, slice(cut, len(near))):
            cut = max(value.end for value in unsafe)
        return start + cut
