"""Scores restoring: plays provider replies back with placeholders, as models really write and stream them."""

import re
from collections.abc import Callable, Iterable, Iterator
from typing import Final

from src.evals.redaction.models import Conversation
from src.redaction.restore import UnrestorableError

MARK: Final = re.compile(r"\{\{(.+?)\}\}")
CHUNK_SIZES: Final = (1, 2, 3, 5, 8, 13)
WAYS: Final = 4
CODE: Final = re.compile(r"[A-Z_]+_\d+")


def _bent(placeholder: str) -> list[str]:
    """How models write a stand-in differently: a code, a number with a phone's marks, or a word."""
    if CODE.fullmatch(placeholder):
        return [
            placeholder.replace("_", " ").capitalize(),  # Person 1
            placeholder.replace("_", " "),  # PERSON 1
            placeholder.lower(),  # person_1
            placeholder.replace("_", "\\_"),  # PERSON\_1, escaped for markdown
        ]
    if not any(map(str.isalpha, placeholder)):
        digits = re.findall(r"\d+", placeholder)
        return [mark.join(digits) for mark in ("-", ".", " ", "")]
    return [
        placeholder.upper(),
        placeholder.lower(),
        re.sub(r"([_*])", r"\\\1", placeholder),
        f"**{placeholder}**",
    ]


def _plain(text: str) -> str:
    """Reason: an upper-case stand-in may come back as an upper-case real name."""
    return text.replace("**", "").casefold()


Restore = Callable[[Iterable[str], dict[str, str]], Iterator[str]]


def _play(sent: str, values: dict[str, str], restore: Restore) -> Iterator[str]:
    """Stream one reply through the restorer once per chunk size."""
    for size in CHUNK_SIZES:
        yield "".join(
            restore(
                [sent[start : start + size] for start in range(0, len(sent), size)],
                values,
            )
        )


def _placeholders(values: dict[str, str]) -> dict[str, str]:
    return {value: placeholder for placeholder, value in values.items()}


def broken_replies(
    conversation: Conversation, values: dict[str, str], restore: Restore
) -> list[str]:
    """Find replies that don't come back exactly, though the model kept every placeholder intact."""
    placeholders = _placeholders(values)
    # Reason: a value the redactor missed went out as is, so it comes back as is
    return [
        reply
        for reply in conversation.replies
        if any(
            restored != MARK.sub(lambda mark: mark[1], reply)
            for restored in _play(
                MARK.sub(lambda mark: placeholders.get(mark[1], mark[1]), reply),
                values,
                restore,
            )
        )
    ]


def unsafe_replies(
    conversation: Conversation, values: dict[str, str], restore: Restore
) -> list[str]:
    """Find altered or invented placeholders that got through: neither restored nor stopped."""
    placeholders = _placeholders(values)
    unsafe = []
    for reply in conversation.replies:
        expected = MARK.sub(lambda mark: mark[1], reply)
        altered = [
            MARK.sub(
                lambda mark, way=way: (
                    _bent(placeholders[mark[1]])[way]
                    if mark[1] in placeholders
                    else mark[1]
                ),
                reply,
            )
            for way in range(WAYS)
        ]
        for sent, wanted in [(text, expected) for text in altered] + [
            (reply + " PERSON_999", None)
        ]:
            try:
                if any(
                    wanted is None or _plain(restored) != _plain(wanted)
                    for restored in _play(sent, values, restore)
                ):
                    unsafe.append(sent)
            except UnrestorableError:
                continue
    return unsafe
