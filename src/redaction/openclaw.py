"""What OpenClaw writes itself around every message, like "[Tue 2026-12-29 15:28 CST]". It's nobody's secret."""

import re
from typing import Final

STAMP: Final = (
    r"\[(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{4}-\d\d-\d\d \d\d:\d\d(?::\d\d)?(?: [A-Z]{1,5}(?:[+-]\d{1,2}(?::?\d\d)?)?)?\] ?"
)
# Reason: only its fixed words. A sender's name or a host in between may be somebody's
FRAME: Final = re.compile(
    rf"{STAMP}|(?<![\w-])gateway-owner(?![\w-])|\bopenclaw:ctx\b|\bRuntime: agent=[\w-]+ \| session=(?:agent:[\w-]+)?"
    r"|\b(?:End )?OpenClaw runtime context\b[:.]?|\bEnd turn instructions\."
    r'|\{"action":"requestLogin","target":"host"'
)


def frame_of(text: str) -> list[tuple[int, int]]:
    """Start and end of everything in a text that OpenClaw wrote. Ask once per text, it reads all of it."""
    return [own.span() for own in FRAME.finditer(text)]


def outside_frame(
    frame: list[tuple[int, int]], start: int, end: int
) -> list[tuple[int, int]]:
    """What's left of a found value without OpenClaw's own words in it.

    Args:
        frame: What OpenClaw wrote in this text, from frame_of
        start: Where the found value starts
        end: Where it ends

    Returns:
        Start and end of each part that OpenClaw didn't write

    """
    edges = [start]
    for first, last in frame:
        if first < end and last > start:
            edges += [max(first, start), min(last, end)]
    parts = zip(edges[::2], [*edges[1::2], end], strict=True)
    return [(first, last) for first, last in parts if first < last]
