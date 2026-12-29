"""One crafted web page, or a long contact list, must not freeze a chat."""

import random
import re
import string
import time

import numpy as np
import pytest

from src.chat.request import Outgoing, prepare
from src.chat.test_provider import SHORTEN
from src.redaction.conceal import Body
from src.redaction.people import LABELS, PeopleFinder, Scores, Token
from src.redaction.restore import StreamRestorer
from src.redaction.rules import find
from src.redaction.test_rules import HOSTILE

SIZE = 20_000
RNG = random.Random(1)  # noqa: S311  # nosec B311: made-up test data


def _words(text: str) -> list[Token]:
    return [
        Token(id=0, start=word.start(), end=word.end())
        for word in re.finditer(r"\S{1,8}\s?|\s", text)
    ]


def _all_names(ids: list[int]) -> Scores:
    """Reason: the most work for our code is a model that takes every word for a name."""
    scores = np.zeros((len(ids), len(LABELS)))
    scores[:, LABELS.index("S-private_person")] = 9
    return scores


def _prepare(text: str) -> Outgoing:
    people = PeopleFinder(_words, _all_names)
    body: Body = {"messages": [{"role": "user", "content": text}]}
    return prepare(body, "model", [find, people.find], SHORTEN, b"seed")


def _letters(size: int) -> str:
    return "".join(RNG.choices(string.ascii_lowercase, k=size))


@pytest.mark.parametrize("piece", HOSTILE)
def test_a_crafted_page_goes_through_in_time(piece: str) -> None:
    """The rules, the name decoding and the swapping together."""
    # Reason: only our own computing time, or a busy computer fails this
    started = time.process_time()

    _prepare((piece * SIZE)[:SIZE])

    assert time.process_time() - started < 30


@pytest.mark.parametrize(
    "values",
    [
        [f"+1 {RNG.randint(200, 999)} 555 {n:04}" for n in range(1000)],
        [f"{_letters(8)}@example.org" for _ in range(1000)],
        [f"password: {_letters(6)}{n}{_letters(4)}" for n in range(1000)],
        [_letters(7).capitalize() for _ in range(2000)],
    ],
    ids=["phones", "emails", "passwords", "names"],
)
def test_a_reply_about_a_long_list_streams_in_time(values: list[str]) -> None:
    """Every chunk looks for every stand-in."""
    # arrange
    text = "\n".join(values)
    sent = _prepare(text)
    reply = "\n".join(sent.text.split("\n")[:40])
    restorer = StreamRestorer(sent.standins)
    started = time.process_time()
    # act
    chunks = [reply[at : at + 4] for at in range(0, len(reply), 4)]
    actual = "".join(map(restorer.feed, chunks)) + restorer.finish()
    seconds = time.process_time() - started
    # assert
    assert actual == "\n".join(values[:40])
    assert seconds < 15
