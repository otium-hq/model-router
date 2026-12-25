"""One idea of a label being near a value: before it, after it, or heading its column."""

import re
from collections.abc import Iterator
from typing import Final, NamedTuple

from src.redaction.text import CAMEL_START, WORD_END

FILLER: Final = (
    r"(?:numbers?|num|no|nr|n[º°]|id|is|was|ist|es|est|[eéè]|card|code|pin|value|text|now|changed|reset|set|from|to|for \w{1,20})(?![A-Za-z0-9])"
)
NOTE: Final = r"\([^()\d\n]{1,20}\)"
TAG: Final = r"</?[a-z]{1,10}[^<>\n]{0,30}>"
PUNCTUATION: Final = r"(?:[^\w\n]|_)"
AFTER: Final = (
    r"""["'*`]{0,3}(?: ?\(| - | (?:is|was) (?:my |her |his |our |the )?)["'*`]{0,3}(?:[a-z]{1,20} ){0,2}"""
)
# "[00:17] Ana: sure, it's " in front of an answer
SPEAKER: Final = (
    r"(?:[\[(]?\d{1,2}:\d{2}(?::\d{2})?(?:\.\d{1,3})?[\])]?[ -]{0,3})?[^\W\d][\w .'-]{0,24}: {1,3}"
    r"(?:[a-z]{1,10}[,.]? ){0,2}?(?:(?:it'?s|it is|that'?s) )?(?:the )?"
)
# "(was " between a new value and the old one
OLD: Final = (
    r"""["'`,;.)]{0,3} ?\(?(?:it )?(?:was|previously|formerly|before that|instead of|replaces|(?:the )?old one(?: was| is)?|to)[: ]{1,3}["'`]?"""
)
DELIMITERS: Final = "|\t;,"
LONGEST_HEADER: Final = 2000
DATA: Final = re.compile(r"\d{5}")


class Near(NamedTuple):
    """The ways to look. Each pattern has a `value` group, those with the label a `label` group too."""

    before: re.Pattern[str]
    after: re.Pattern[str]
    asked: re.Pattern[str]
    old: re.Pattern[str]
    label: re.Pattern[str]
    value: re.Pattern[str]


def near(label: str, value: str, punctuation: str = PUNCTUATION) -> Near:
    """Compile a label and the values it can name. Every repeat is capped, so hostile text stays cheap."""
    name = rf"{CAMEL_START}(?P<label>{label}){WORD_END}"
    gap = (
        rf"(?P<gap>(?:{punctuation}{{0,40}}(?:{NOTE}|{TAG}|{FILLER})){{0,4}}{punctuation}{{0,40}}"
        rf"(?:\n{punctuation}{{0,20}})?)"
    )
    word = rf"(?<![A-Z0-9])(?P<value>{value})"
    return Near(
        before=re.compile(rf"(?i){name}{gap}{word}"),
        after=re.compile(rf"(?i){word}{AFTER}{name}"),
        asked=re.compile(
            rf"(?i){name}[^\d\n]{{0,30}}\n{SPEAKER}{word}(?=[.!]?(?:\n|$))"
        ),
        old=re.compile(rf"(?i){OLD}(?P<value>{value})"),
        label=re.compile(rf"(?i){name}"),
        value=re.compile(rf"(?i){word}"),
    )


def _lines(text: str) -> Iterator[tuple[int, int]]:
    start = 0
    for line in text.splitlines(keepends=True):
        yield start, start + len(line.rstrip("\r\n"))
        start += len(line)


def _cell(
    text: str, line: tuple[int, int], delimiter: str, column: int
) -> tuple[int, int]:
    start, end = line
    for _ in range(column):
        start = text.index(delimiter, start, end) + 1
    stop = text.find(delimiter, start, end)
    return start, end if stop < 0 else stop


def _columns(
    text: str, line: tuple[int, int], delimiter: str, label: re.Pattern[str]
) -> set[int]:
    """Columns this line heads with the label. Data rows, paths and prose aren't headers."""
    # Reason: counting through a line for every label in it gets slow, and no real header is that long
    if line[1] - line[0] > LONGEST_HEADER or DATA.search(text, *line):
        return set()
    columns = {
        text.count(delimiter, line[0], found.start("label"))
        for found in label.finditer(text, *line)
    }
    cells = {column: _cell(text, line, delimiter, column) for column in columns}
    return {
        column
        for column, (start, end) in cells.items()
        if end - start <= 40 and "/" not in text[start:end]
    }


def cells_under(text: str, label: re.Pattern[str]) -> Iterator[tuple[int, int]]:
    """Every cell below a header that carries the label, in markdown, CSV and tab tables."""
    lines = list(_lines(text))
    for delimiter in DELIMITERS:
        # Reason: a table's own rows are never read as headers again, or cost grows with the square
        done = 0
        for row, line in enumerate(lines):
            width = text.count(delimiter, *line)
            columns = (
                _columns(text, line, delimiter, label)
                if width and row >= done
                else set()
            )
            if not columns:
                continue
            done = row + 1
            while done < len(lines) and text.count(delimiter, *lines[done]) == width:
                yield from (
                    _cell(text, lines[done], delimiter, column) for column in columns
                )
                done += 1


def _is_word(found: re.Match[str]) -> bool:
    return str(found["value"]).rstrip(".,!?)").isalpha()


def find_near(text: str, pattern: Near) -> Iterator[re.Match[str]]:
    """Yield a match for each value the label names."""
    for found in pattern.before.finditer(text):
        yield found
        old = pattern.old.match(text, found.end("value"))
        # Reason: "is required, was optional" is prose
        if old and not (_is_word(found) and _is_word(old)):
            yield old
    yield from pattern.asked.finditer(text)
    yield from pattern.after.finditer(text)
    for start, end in cells_under(text, pattern.label):
        if found := pattern.value.search(text, start, end):
            yield found
