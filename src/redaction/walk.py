"""Visits every piece of text in a request, also inside JSON packed in a string."""

import json
import re
from collections.abc import Callable
from typing import Final, Optional

from pydantic import BaseModel, ConfigDict, JsonValue

# Reason: these steer the API, they aren't read as text
API_NAMES: Final = frozenset(
    {"model", "role", "type", "id", "tool_call_id", "name", "object", "required"}
)
TOKEN: Final = re.compile(
    r'"(?:[^"\\]|\\.)*+"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?', re.DOTALL
)
KEY_END: Final = re.compile(r"\s*:")


class Piece(BaseModel):
    """One string or number, and the field it's in."""

    model_config = ConfigDict(frozen=True)

    text: str
    field: Optional[str] = None
    is_key: bool = False
    is_number: bool = False


# Gets a piece, returns its new text
Visit = Callable[[Piece], str]


def _read(token: str) -> str:
    """A JSON string's text. Half an emoji becomes a question mark, as nothing can send it."""
    text = str(json.loads(token, strict=False))
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def is_packed(text: str) -> bool:
    """Whether a string is a JSON object or list."""
    if text.lstrip()[:1] not in ("{", "["):
        return False
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def _written(piece: Piece, new: str) -> str:
    """A changed piece as JSON. A number stays one if it still can be."""
    is_number = re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?", new) is not None
    return new if piece.is_number and is_number else json.dumps(new, ensure_ascii=False)


def walk_packed(text: str, visit: Visit) -> str:
    """Visit JSON token by token. Reason: whatever isn't changed stays byte for byte."""
    parts: list[str] = []
    done, field = 0, None
    for token in TOKEN.finditer(text):
        is_string = token[0].startswith('"')
        raw = _read(token[0]) if is_string else token[0]
        is_key = is_string and KEY_END.match(text, token.end()) is not None
        piece = Piece(
            text=raw,
            field=None if is_key else field,
            is_key=is_key,
            is_number=not is_string,
        )
        new = walk_text(piece, visit)
        if is_key:
            field = raw
        if new != raw:
            parts += [text[done : token.start()], _written(piece, new)]
            done = token.end()
    return "".join(parts) + text[done:]


def walk_text(piece: Piece, visit: Visit) -> str:
    """Visit one string, or what's packed in it."""
    if not piece.is_number and not piece.is_key and is_packed(piece.text):
        return walk_packed(piece.text, visit)
    return visit(piece)


def walk(node: JsonValue, visit: Visit, field: Optional[str] = None) -> JsonValue:
    """Visit every text in a message or tool, and return it with the new texts."""
    match node:
        case str():
            return walk_text(Piece(text=node, field=field), visit)
        case list():
            return [walk(item, visit, field) for item in node]
        case dict():
            return {
                key: (
                    value
                    if key in API_NAMES and isinstance(value, (str, list))
                    else walk(value, visit, key)
                )
                for key, value in node.items()
            }
        case _:
            return node
