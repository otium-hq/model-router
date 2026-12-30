import os
import re

import numpy as np
import pytest

from src.redaction.evidence import is_believable
from src.redaction.people import LABELS, PIECE, PeopleFinder, Scores, Token
from src.redaction.text import Span


def _words(text: str) -> list[Token]:
    return [
        Token(id=len(word[0]), start=word.start(), end=word.end())
        for word in re.finditer(r"\S+", text)
    ]


def _scores(tags: list[str], sure: float = 20.0) -> Scores:
    scores = np.zeros((len(tags), len(LABELS)), dtype=np.float64)
    for row, tag in enumerate(tags):
        scores[row, LABELS.index(tag)] = sure
    return scores


def test_a_name_and_an_address_are_found() -> None:
    """Tags become spans in the text."""
    # arrange
    text = "ask Niamh Zubiri at 12 Elm Road now"
    tags = ["O", "B-private_person", "E-private_person", "O"]
    tags += ["B-private_address", "I-private_address", "E-private_address", "O"]
    finder = PeopleFinder(_words, lambda _: _scores(tags))
    # act
    actual = finder.find(text)
    # assert
    expected = [
        Span(start=4, end=16, kind="person"),
        Span(start=20, end=31, kind="address"),
    ]
    assert actual == expected


def test_the_end_of_a_sentence_is_not_part_of_an_address() -> None:
    """With the full stop in it, a reply went to a mailbox that doesn't exist."""
    # arrange
    finder = PeopleFinder(_words, lambda _: _scores(["O", "S-private_email", "O"]))
    # act
    actual = finder.find("Write: niamh@post.example. Thanks")
    # assert
    assert actual == [Span(start=7, end=25, kind="email")]


@pytest.mark.parametrize(
    ("text", "kind", "hidden"),
    [
        ("You're OTIUM", "private_person", ["OTIUM"]),
        ("You\u2019re", "private_person", []),
        ("OpenClaw", "private_person", []),
        ("Mercury.", "private_person", []),
        ("@Minerva", "private_person", []),
        ("Atlas", "private_person", []),
        ("Vulcan", "private_person", []),
        ("Fiscus", "private_person", []),
        ("Janus!", "private_person", []),
        ("Janus Kowalczyk", "private_person", ["Janus Kowalczyk"]),
        ("O'Brien-Katz", "private_person", ["O'Brien-Katz"]),
        ("to ida@post.example about invoice 5521", "private_email", ["ida@post.example"]),
        ("Bram bram@post.example", "private_email", ["Bram bram@post.example"]),
        ("account 88204417 ida@post.example", "private_email", ["account 88204417 ida@post.example"]),
        ("kx-88204418 ida@post.example", "private_email", ["kx-88204418 ida@post.example"]),
        ("ida at post dot example", "private_email", ["ida at post dot example"]),
        ('5521" ? Probably "5521', "account_number", []),
        ("5521' or '5522", "account_number", []),
        ("KX-88204417` or `KX-88204418", "account_number", ["KX-88204417", "KX-88204418"]),
        ("\u20195521\u2018 oder \u201a5522", "account_number", []),
        ('KX-88204417" or "KX-88204418', "account_number", ["KX-88204417", "KX-88204418"]),
    ],
)  # fmt: skip
def test_only_the_value_itself_is_hidden(
    text: str, kind: str, hidden: list[str]
) -> None:
    """ "You're" became a name everywhere, and a payment went out with a made-up reference."""
    # arrange
    size = len(text.split())
    tags = [f"B-{kind}", *[f"I-{kind}"] * (size - 2), f"E-{kind}"]
    tags = tags if size > 1 else [f"S-{kind}"]
    finder = PeopleFinder(_words, lambda _: _scores(tags))
    # act
    actual = [text[span.start : span.end] for span in finder.find(text)]
    # assert
    assert actual == hidden


def test_a_broken_run_of_tags_still_hides_the_whole_name() -> None:
    """Leaving out the first word would send half a name."""
    # arrange: the model is unsure about the first word, and an end can't stand alone
    scores = _scores(["O", "E-private_person"])
    scores[0, LABELS.index("O")] = 0
    finder = PeopleFinder(_words, lambda _: scores)
    # act
    actual = finder.find("Niamh Zubiri")
    # assert
    assert actual == [Span(start=0, end=12, kind="person")]


def test_dates_and_links_stay_readable() -> None:
    """The model needs both for normal tasks."""
    # arrange
    finder = PeopleFinder(
        _words, lambda _: _scores(["S-private_date", "S-private_url"])
    )
    # act
    actual = finder.find("tomorrow example.com")
    # assert
    assert actual == []


def test_a_long_text_is_read_in_pieces_that_line_up() -> None:
    """A wrong border would hide the wrong words."""
    # arrange: only the word of 5 letters is a name, right on a border between pieces
    words = ["to"] * (2 * PIECE + 10)
    words[PIECE] = "Niamh"
    seen: list[int] = []

    def run(ids: list[int]) -> Scores:
        seen.append(len(ids))
        return _scores(["S-private_person" if i == 5 else "O" for i in ids])

    # act
    actual = PeopleFinder(_words, run).find(" ".join(words))
    # assert
    assert actual == [Span(start=3 * PIECE, end=3 * PIECE + 5, kind="person")]
    assert max(seen) < len(words)


def test_an_unchanged_message_is_read_once() -> None:
    """Otherwise each turn of a long chat gets slower."""
    # arrange: an agent sends the whole chat again each turn
    runs: list[int] = []

    def run(ids: list[int]) -> Scores:
        runs.append(1)
        return _scores(["O"] * len(ids))

    finder = PeopleFinder(_words, run)
    # act
    finder.find("same text")
    finder.find("same text")
    # assert
    assert len(runs) == 1


@pytest.mark.parametrize(
    ("text", "hidden"), [("Wire 75 dollars", False), ("Acct KX88 dollars", True)]
)
def test_an_amount_is_no_account(text: str, hidden: bool) -> None:
    """Made-up digits in "wire 75" would send another amount."""
    scores = _scores(["B-account_number", "E-account_number", "O"])

    actual = PeopleFinder(_words, lambda _: scores).find(text)

    assert bool(actual) == hidden


@pytest.mark.parametrize(
    ("text", "word", "sure", "hidden"),
    [
        ("ask Niamh about it", "Niamh", -3.0, True),
        ("the dishwasher leaks", "dishwasher", -3.0, False),
        ("my sister niamh leaks", "niamh", -5.0, True),
        ("cc niamh on it", "niamh", -5.0, True),
        ("meine schwester niamh kommt", "niamh", -7.0, True),
        ("my sister called me", "called", -14.0, False),
        ("paid with Amex today", "Amex", 3.0, False),
        ("BEGIN: VCARD", "BEGIN:", -3.0, False),
        ("see you Friday then", "Friday", 5.0, False),
        ("ask niamh about it", "niamh", 3.0, True),
    ],
)
def test_a_word_not_written_like_a_name_needs_more_evidence(
    text: str, word: str, sure: float, hidden: bool
) -> None:
    """A made-up name for a dishwasher makes nonsense of the chat."""
    # arrange
    scores = _scores(["O"] * len(text.split()))
    row = text.split().index(word)
    scores[row] = -50
    scores[row, 0], scores[row, LABELS.index("S-private_person")] = 0, sure
    finder = PeopleFinder(_words, lambda _: scores)
    # act
    actual = finder.find(text)
    # assert
    assert bool(actual) == hidden


@pytest.mark.parametrize(
    ("text", "found", "hidden"),
    [
        ("took 48211 ms", "took 48211 ms", False),
        ("on 192.168.4.20:8443", "192.168.4.20:8443", False),
        ("numpy 2.14.31-beta.4", "2.14.31-beta.4", False),
        (
            "3f2b8c1e-77aa-4d0b-9e21-5c6d7e8f9a0b",
            "3f2b8c1e-77aa-4d0b-9e21-5c6d7e8f9a0b",
            False,
        ),
        (
            "key 5d41402abc4b2a76b9719d911017c592",
            "5d41402abc4b2a76b9719d911017c592",
            True,
        ),
        ("ref KX-88204417", "KX-88204417", True),
        ("2026-12-23T03:02:10Z backup", "2026-12-23T03:02:10Z", False),
        ("start 2027-01-31T14:00 end", "2027-01-31T14:00", False),
        ("2026-12-23T03:02:10.512+01:00", "2026-12-23T03:02:10.512+01:00", False),
        ("2026-12-23T03:02:10Z KX-88204417", "2026-12-23T03:02:10Z KX-88204417", True),
    ],
)
def test_machine_numbers_stay(text: str, found: str, hidden: bool) -> None:
    """However sure the model is. After "key" a hash may be a real key."""
    start = text.index(found)

    actual = is_believable(text, start, start + len(found), "secret", 9.0)

    assert actual == hidden


def test_the_library_behind_the_name_model_reports_to_nobody() -> None:
    """onnxruntime sends usage data to Microsoft unless this is set before it starts."""
    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"
