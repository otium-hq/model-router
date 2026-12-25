"""Puts real values into a shell command, quoted for the spot each one lands in."""

import re
import shlex
from collections.abc import Sequence
from typing import Final

from pydantic import BaseModel, ConfigDict

# letters of any script, digits, and signs no shell or language gives a meaning
PLAIN: Final = re.compile(r"[\w@.+,:/ -]*")
# Reason: here a second shell or language reads the value again, after our quotes are gone
READ_TWICE: Final = re.compile(
    r"\$[({'\"]|`|<<|[<>]\(|(?:^|\s)#|(?<![\w-])(?:eval|exec|source|case|xargs|parallel|watch|ssh|su|"
    r"(?:ba|z|da|k|fi)?sh|python[\d.]*|node|deno|bun|perl|ruby|php|lua|osascript|pwsh|powershell|"
    r"sqlite3?|psql|mysql|mariadb|mongosh|redis-cli|duckdb|jq|yq|awk|gawk|sed|tmux|screen)(?![\w-])"
)
HEREDOC: Final = re.compile(
    r"""<<(?P<tab>-?)[ \t]*(?P<quote>['"]?)(?P<end>\w+)(?P=quote)[^\n]*\n"""
)


class Fill(BaseModel):
    """One stretch of a command to replace with a real value."""

    model_config = ConfigDict(frozen=True)

    start: int
    end: int
    value: str


class UnsafeSpotError(Exception):
    """A value can't be quoted safely where it lands. The command must not run."""


def _heredocs(command: str) -> list[tuple[range, re.Match[str]]]:
    """Find each heredoc's body."""
    bodies = []
    for opened in HEREDOC.finditer(command):
        ended = re.compile(
            rf"^{'[\t]*' if opened['tab'] else ''}{re.escape(opened['end'])}$", re.M
        ).search(command, opened.end())
        bodies.append(
            (range(opened.end(), ended.start() if ended else len(command)), opened)
        )
    return bodies


def _quote_at(command: str, stop: int) -> str:
    """Which quote is open at a spot: ' or " or none."""
    quote, i = "", 0
    while i < stop:
        char = command[i]
        if char == "\\" and quote != "'":
            i += 2
            continue
        if char in "'\"" and quote in ("", char):
            quote = "" if quote else char
        i += 1
    return quote


def _in_heredoc(command: str, fill: Fill, opened: re.Match[str]) -> str:
    """A body is taken as it is, up to its end line."""
    before = command[: opened.start()] + command[opened.end("end") : opened.end()]
    literal = opened["quote"] and not READ_TWICE.search(before)
    if "\n" in fill.value or not (literal or PLAIN.fullmatch(fill.value)):
        raise UnsafeSpotError("a heredoc can't hold this value")
    line_start = command.rfind("\n", 0, fill.start) + 1
    line_end = (command + "\n").find("\n", fill.end)
    line = command[line_start : fill.start] + fill.value + command[fill.end : line_end]
    if line.strip() == opened["end"]:
        raise UnsafeSpotError("the value would end the heredoc")
    return fill.value


def _quoted(command: str, fill: Fill) -> str:
    for body, opened in _heredocs(command):
        if fill.start in body:
            return _in_heredoc(command, fill, opened)
    if not PLAIN.fullmatch(fill.value) and READ_TWICE.search(command):
        raise UnsafeSpotError("something would read this value a second time")
    quote = _quote_at(command, fill.start)
    word_start = command[: fill.start].removesuffix(quote)[-1:]
    if fill.value.startswith("-") and (not word_start or word_start.isspace()):
        raise UnsafeSpotError("the value would become an option")
    match quote:
        case "'":
            return fill.value.replace("'", "'\\''")
        case '"':
            return re.sub(r'([\\"$`])', r"\\\1", fill.value)
        case _:
            return shlex.quote(fill.value)


def fill_command(command: str, fills: Sequence[Fill]) -> str:
    """Put real values into a command.

    Args:
        command: What the model wrote, with stand-ins in it
        fills: Where each stand-in is, and its real value; they don't overlap

    Returns:
        The command, where each value is exactly one piece of text to the shell

    Raises:
        UnsafeSpotError: If a value can't be quoted safely where it lands

    """
    parts: list[str] = []
    done = 0
    for fill in sorted(fills, key=lambda fill: fill.start):
        parts += [command[done : fill.start], _quoted(command, fill)]
        done = fill.end
    return "".join(parts) + command[done:]


def without_overlaps(fills: list[Fill]) -> list[Fill]:
    """The first and longest: a whole email before the name in it, a whole number before its end."""
    kept: list[Fill] = []
    for fill in sorted(fills, key=lambda fill: (fill.start, -fill.end)):
        if not kept or fill.start >= kept[-1].end:
            kept.append(fill)
    return kept
