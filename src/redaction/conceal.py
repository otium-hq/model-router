"""Swaps personal values in a chat request for stand-ins, before it leaves the home."""

import json
import re
from collections.abc import Callable, Sequence
from typing import Final, Optional

from pydantic import JsonValue

from src.redaction.first_names import NAME_WORD, first_names, surnames
from src.redaction.not_covered import without_not_covered
from src.redaction.standins import StandIns
from src.redaction.swap import SHORT_NAME, swapper
from src.redaction.text import Span
from src.redaction.walk import Piece, walk

Detector = Callable[[str], list[Span]]
Body = dict[str, JsonValue]
# Reason: {"label": "passport no", "value": "X48291"}: "value" would come between the two
NO_LABEL: Final = frozenset({"value", "val", "text", "content", "data", "answer"})

# Agents send the model's own thinking and tool calls back
THINKING: Final = "reasoning_content"
CALLS: Final = "tool_calls"
NAMES: Final = frozenset({"person", "family"})
OWN_WORDS: Final = frozenset({THINKING, CALLS})
HIDDEN_IN: Final = ("tools", "response_format", "messages")

LABEL_WORD: Final = re.compile(r"[A-Za-z]{3,}[ :]+")


class _Page:
    """One message laid out as plain text, so a label in one field is near a value in the next."""

    def __init__(self) -> None:
        self.text = ""
        self.pieces: list[tuple[int, Piece]] = []
        self._field: Optional[str] = None

    def add(self, piece: Piece) -> str:
        """Lay out one piece as `field: value`, one per line. Returns it unchanged."""
        if piece.is_key and piece.text.lower() in NO_LABEL:
            return piece.text
        new_field = piece.field not in (self._field, None, *NO_LABEL)
        if new_field:
            self.text += f"{piece.field}: "
        self._field = piece.text if piece.is_key else piece.field
        self.pieces.append((len(self.text), piece))
        self.text += piece.text + (": " if piece.is_key else "\n")
        return piece.text


def lay_out(node: JsonValue) -> _Page:
    """What the detectors read of a message."""
    page = _Page()
    walk(node, page.add)
    return page


def _without_label(text: str, spans: Sequence[Span]) -> list[Span]:
    """ "IBAN DE89 3704" is left out if another rule found "DE89 3704". The "Ida" in "Ida Kelly" is no label."""
    starts: dict[int, set[int]] = {}
    for span in spans:
        if span.kind != "family":  # Reason: in "Calle García", "Calle" is no label
            starts.setdefault(span.end, set()).add(span.start)
    return [
        span
        for span in spans
        if span.kind == "person"
        or not any(
            LABEL_WORD.fullmatch(text, span.start, start)
            for start in starts.get(span.end, ())
            if start > span.start
        )
    ]


def _values_in(page: _Page, spans: Sequence[Span]) -> dict[str, str]:
    """Each found value and its kind. A span over two fields is two values."""
    found: dict[str, str] = {}
    for start, piece in page.pieces:
        end = start + len(piece.text)
        for span in spans:
            if span.start >= end or span.end <= start:
                continue
            value = piece.text[max(span.start - start, 0) : span.end - start].strip()
            if piece.is_number:
                value = piece.text.lstrip("-")  # a number goes whole
            for part, kind in _by_kind(value, span.kind):
                found.setdefault(part, kind)
    return {
        value: kind
        for value, kind in found.items()
        if len(value) > 2 or kind == "family"
    }


def _by_kind(value: str, kind: str) -> list[tuple[str, str]]:
    """Reason: a made-up name replaces letters only, so digits can't go as part of a person."""
    if kind != "person" or not re.search(r"\d", value):
        return [(value, kind)]
    return [
        (word, "account" if re.search(r"\d", word) else kind)
        for word in re.split(r"[\s,;]+", value)
    ]


def _without_first_names(found: dict[str, str], standins: StandIns) -> dict[str, str]:
    """First names may go out. A surname is a leak, also without the first name."""
    family = {value.casefold() for value, kind in found.items() if kind == "family"}
    people = [value for value, kind in found.items() if kind == "person"]
    whole = [value for value in people if surnames(value)]
    full = [value for value in whole if not NAME_WORD.fullmatch(value)]
    in_full = [name for value in full for name in surnames(value)]
    standins.surnames |= family | {name.casefold() for name in in_full}
    # Reason: a lone "Oluwaseyi" is on no list, but "Oluwaseyi Okonkwo" says what it is
    firsts = {
        word[0].casefold()
        for value in people
        for word in NAME_WORD.finditer(value)
        if word.start() in first_names(value)
    } - standins.surnames
    alone = [value for value in whole if value.casefold() not in firsts]
    # Reason: a short name typed in small letters is often a normal word
    parts = [
        name
        for name in in_full
        if len(name) > 2 and (not name.islower() or len(name) > SHORT_NAME)
    ]
    others = {value: kind for value, kind in found.items() if kind != "person"}
    hidden = (value for value in (*parts, *alone) if value.casefold() not in family)
    return dict.fromkeys(hidden, "person") | others


def _find_in(
    items: Sequence[JsonValue], detectors: Sequence[Detector]
) -> dict[str, str]:
    """Every personal value in some messages or tools, and its kind."""
    found: dict[str, str] = {}
    for item in items:
        page = lay_out(item)
        spans = [span for detect in detectors for span in detect(page.text)]
        spans = without_not_covered(page.text, _without_label(page.text, spans))
        found = _values_in(page, spans) | found
    return found


def _without(item: JsonValue, *keys: str) -> JsonValue:
    if not isinstance(item, dict):
        return item
    return {key: value for key, value in item.items() if key not in keys}


def conceal(body: Body, detectors: Sequence[Detector], standins: StandIns) -> Body:
    """Hide every personal value in a request.

    Args:
        body: A chat completions request
        detectors: Each finds the spans to hide in a text
        standins: This conversation's stand-ins; new ones are added

    Returns:
        The request to send, with a stand-in for each value wherever it occurs

    """
    parts = {key: body[key] for key in HIDDEN_IN if key in body}
    standins.avoid(json.dumps(parts, ensure_ascii=False))
    lists = [part if isinstance(part, list) else [part] for part in parts.values()]
    items = [item for part in lists for item in part]
    found = _find_in([_without(i, THINKING, CALLS) for i in items], detectors)
    names: dict[str, str] = {}
    codes: dict[str, str] = {}

    def hide(item: JsonValue) -> JsonValue:
        if not isinstance(item, dict) or not item.keys() & OWN_WORDS:
            return walk(
                item, swapper(_without_first_names(names | found, standins), standins)
            )
        # Reason: in its thinking and searches, "mango salad" can look like a name. From here on
        # only, so a tool's answer is safe and what the person said before stays
        own = _find_in([item.get(THINKING), _without(item, THINKING)], detectors)
        names.update({k: v for k, v in own.items() if v in NAMES})
        codes.update({k: v for k, v in own.items() if v not in NAMES})
        # Reason: a made-up number in its notes ended up in a payment. A code can't pass for one
        known = _without_first_names(names | found, standins)
        coded = swapper(codes | known, standins, codes.keys() - known.keys())
        own_words = {key: value for key, value in item.items() if key in OWN_WORDS}
        hidden = [
            walk(_without(item, THINKING, CALLS), swapper(known, standins)),
            walk(own_words, coded),
        ]
        texts = {
            k: v for part in hidden if isinstance(part, dict) for k, v in part.items()
        }
        return {key: texts[key] for key in item}

    return body | {
        key: [hide(item) for item in part] if isinstance(part, list) else hide(part)
        for key, part in parts.items()
    }
