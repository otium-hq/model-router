"""Our own prompts are public, so a name in them is no personal detail."""

from collections.abc import Sequence
from pathlib import Path
from typing import Final

from src.redaction.conceal import Detector
from src.redaction.text import Span

# Reason: the owner and the agents write in these, wherever they are
PRIVATE: Final = frozenset({"USER.md", "MEMORY.md", "IDENTITY.md"})


def read_lines(paths: Sequence[Path]) -> frozenset[str]:
    """Every line of our own prompts.

    Args:
        paths: Files, or folders whose .md files all count

    Raises:
        FileNotFoundError: If one isn't there

    """
    files: list[Path] = []
    for path in paths:
        if not path.exists():
            raise FileNotFoundError(path)
        files += sorted(path.rglob("*.md")) if path.is_dir() else [path]
    lines = [
        line.rstrip()
        for file in files
        if file.name not in PRIVATE
        for line in file.read_text().splitlines()
    ]
    return frozenset(line for line in lines if line)


def without_public(detect: Detector, lines: frozenset[str]) -> Detector:
    """Leave out what's found in our own lines, if the whole line is there word for word.

    Agents get them as instructions and as skill files they read. A name that's also found
    in any other line is still hidden everywhere.
    """

    def is_public(text: str, span: Span) -> bool:
        start = text.rfind("\n", 0, span.start) + 1
        end = text.find("\n", span.end)
        touched = text[start : end if end >= 0 else len(text)].split("\n")
        return all(line.rstrip() in lines for line in touched)

    def find(text: str) -> list[Span]:
        return [span for span in detect(text) if not is_public(text, span)]

    return find
