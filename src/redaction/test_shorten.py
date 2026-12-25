import json
import re
import threading
import time

import pytest
from pydantic import JsonValue

from src.redaction.conceal import Body
from src.redaction.people import PeopleFinder, Scores, Token
from src.redaction.rules import find
from src.redaction.shorten import Shortener
from src.redaction.test_people import _scores
from src.redaction.text import Span

LIMIT = 40


def _words(text: str) -> list[Token]:
    return [
        Token(id=0, start=word.start(), end=word.end())
        for word in re.finditer(r"\S+", text)
    ]


def _names(text: str) -> list[Span]:
    return [
        Span(start=name.start(), end=name.end(), kind="person")
        for name in re.finditer("Niamh Zubiri", text)
    ]


@pytest.fixture
def shorten() -> Shortener:
    """Every word is a token."""
    return Shortener(_words, [find, _names], LIMIT)


def _tool(content: str) -> Body:
    return {"role": "tool", "content": content}


@pytest.mark.parametrize(
    ("value", "words_before", "kept"),
    [
        ("+1 503 555 0142", 30, True),  # before the cut
        ("+1 503 555 0142", 38, False),  # across it
        ("Niamh Zubiri", 39, False),
        ("fern8larks is the password", 39, False),  # its label is after the cut
        ("+1 503 555 0142", 50, False),  # after it
    ],
)
def test_a_value_near_the_cut_goes_whole_or_not_at_all(
    shorten: Shortener, value: str, words_before: int, kept: bool
) -> None:
    """Half a value isn't recognised, so half of one would leave the home."""
    # arrange
    text = "word " * words_before + value + " word" * 60
    # act
    actual = str(shorten(_tool(text))["content"])
    # assert
    whole = value in actual
    parts = [part for part in value.split()[:1] if part in actual]
    assert (whole, bool(parts)) == (kept, kept)


def test_the_note_says_where_to_read_on(shorten: Shortener) -> None:
    """A model that isn't told says the page doesn't have it. And no rule takes the note for a code."""
    actual = str(shorten(_tool("my code\nword " * 100))["content"])

    assert actual.startswith("my code\nword my")
    assert "only the first 172 of 1.3k characters" in actual
    assert "Read on from character 172 or line 14" in actual
    assert find(actual) == []


def test_only_long_messages_from_tools_and_people_are_cut(shorten: Shortener) -> None:
    """A system prompt without its end would break the agent, and nobody would notice."""
    long = "word " * 100
    untouched: list[Body] = [
        {"role": "system", "content": long},
        {"role": "assistant", "content": long},
        {"role": "user", "content": "word " * LIMIT},
        {"role": "tool", "content": None},
    ]

    assert [shorten(message) for message in untouched] == untouched
    assert shorten({"role": "user", "content": long})["content"] != long


def test_the_parts_of_a_message_share_the_limit(shorten: Shortener) -> None:
    """Or a page in fifty parts would take fifty times as long."""
    parts: list[JsonValue] = [{"type": "text", "text": "word " * 30} for _ in range(5)]

    actual = shorten({"role": "tool", "content": parts})["content"]

    assert json.dumps(actual).count("word") <= LIMIT


def test_a_question_after_a_long_page_stays_whole(shorten: Shortener) -> None:
    """OpenClaw's PDF tool sends the text first and what to do with it last."""
    page: JsonValue = {"type": "text", "text": "word " * 200}
    question: JsonValue = {"type": "text", "text": "When does the lease end?"}

    actual = shorten({"role": "user", "content": [page, question]})["content"]

    assert isinstance(actual, list)
    assert actual[1] == question
    assert actual[0] != page
    assert json.dumps(actual).count("word") <= LIMIT - 5


def test_a_long_message_from_a_person_keeps_its_end(shorten: Shortener) -> None:
    """A pasted text has no next part to get, and the question is often under it."""
    text = "Read this. " + "lorem " * 200 + "When does it end?"

    actual = str(shorten({"role": "user", "content": text})["content"])

    assert actual.startswith("Read this. lorem")
    assert actual.endswith("\n\nWhen does it end?")
    assert "The middle was left out" in actual
    assert "as a file" in actual
    assert actual.count("lorem") <= LIMIT - 6
    assert find(actual) == []


@pytest.mark.parametrize(
    ("value", "words_after", "kept"),
    [
        ("+1 503 555 0142", 0, True),
        ("+1 503 555 0142", 2, False),  # across the start of the end
        ("Niamh Zubiri", 3, False),
        ("the password of the old laptop is fern8larks", 2, False),  # label left out
        ("+1 503 555 0142", 30, False),
    ],
)
def test_a_value_near_the_kept_end_goes_whole_or_not_at_all(
    shorten: Shortener, value: str, words_after: int, kept: bool
) -> None:
    """The end starts after a value, and never has one without its label."""
    # arrange
    text = "lorem " * 100 + value + " lorem" * words_after
    # act
    actual = str(shorten({"role": "user", "content": text})["content"])
    # assert
    last = value.split()[-1]
    assert (value in actual, last in actual) == (kept, kept)


def test_cut_json_keeps_names_readable(shorten: Shortener) -> None:
    """Cut JSON can't be opened any more, and nothing finds a name in \\u1ec5."""
    page = json.dumps({"note": "Nguy\u1ec5n called", "text": "word " * 60})

    actual = str(shorten(_tool(page))["content"])

    assert actual.startswith("note: Nguy\u1ec5n called\n")


def test_the_same_text_at_once_is_worked_out_once() -> None:
    """An agent that gives up and asks again would double the work each time."""
    # arrange
    runs: list[int] = []

    def slow(ids: list[int]) -> Scores:
        runs.append(1)
        time.sleep(0.1)
        return _scores(["O"] * len(ids))

    finder = PeopleFinder(_words, slow)
    askers = [threading.Thread(target=finder.find, args=["hello"]) for _ in range(4)]
    # act
    for asker in askers:
        asker.start()
    for asker in askers:
        asker.join()
    # assert
    assert len(runs) == 1
