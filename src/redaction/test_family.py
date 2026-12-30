"""The family's own surnames always stay home, whatever the name model thinks."""

import json
import time
from pathlib import Path

import pytest

from src.app import load_detectors
from src.config import load_config
from src.redaction.conceal import Body, conceal
from src.redaction.family import family_finder, read_family
from src.redaction.restore import restore_text
from src.redaction.standins import StandIns
from src.redaction.text import Span

FAMILY = "García López\nZubiri\nO'Brien\nCook\nPotter\nRose\nNg\nVulcan\n\n"


def _sent(text: str, folder: Path, *people: str) -> tuple[str, StandIns]:
    """The message as it leaves the home. people is what the name model finds."""
    file = folder / "family"
    file.write_text(FAMILY)

    def model(page: str) -> list[Span]:
        return [
            Span(start=page.find(name), end=page.find(name) + len(name), kind="person")
            for name in people
            if name in page
        ]

    standins = StandIns(seed=b"chat 1")
    chat: Body = {"messages": [{"role": "user", "content": text}]}
    body = conceal(chat, [family_finder(read_family(file)), model], standins)
    messages = body["messages"]
    assert isinstance(messages, list) and isinstance(messages[0], dict)
    return str(messages[0]["content"]), standins


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("ask Zubiri", "Zubiri"),
        ("ask zubiri", "zubiri"),
        ("ask ZUBIRI", "ZUBIRI"),
        ("Zubiri's car", "Zubiri"),
        ("ZUBIRI\u2019S CAR", "ZUBIRI"),
        ("only García came", "García"),
        ("only garcia came", "garcia"),
        ("only Garci\u0301a came", "Garci\u0301a"),
        ("LOPEZ, table for two", "LOPEZ"),
        ("the García-López wedding", "López"),
        ("scan_garcia_2024.pdf", "garcia"),
        ("zubiri2024.jpg", "zubiri"),
        ("Pat O'Brien", "O'Brien"),
        ("Pat O\u2019Brien's", "O\u2019Brien"),
        ("pat obrien", "obrien"),
        ("Dear Mr. Cook", "Cook"),
        ("COOK, PAT", "COOK"),
        ("ask Rose about it", "Rose"),
        ("Hi, I'm Vulcan.", "Vulcan"),
        ("Dr. Ng called", "Ng"),
        ('{"last_name": "Zubiri"}', "Zubiri"),
    ],
)
def test_a_family_name_never_goes_out(text: str, name: str, tmp_path: Path) -> None:
    """The name model found nothing here, and the answer still has the real name."""
    # act
    sent, standins = _sent(text, tmp_path)
    # assert
    assert name not in sent
    assert restore_text(sent, standins) == text


@pytest.mark.parametrize(
    "text",
    [
        "I'll cook the rice",
        "a rose for the potter",
        "the length in kg",
        "Rosemary and Cookies",
        "de la calle",
        "Lopezia is a plant",
    ],
)
def test_normal_words_stay(text: str, tmp_path: Path) -> None:
    """Only a capital makes "Cook" a name."""
    assert _sent(text, tmp_path)[0] == text


def test_a_name_with_a_capital_leaves_the_same_word_alone(tmp_path: Path) -> None:
    """Also when the name model found the person."""
    # act
    sent, _ = _sent("Ana Potter is a potter", tmp_path, "Ana Potter")
    # assert
    assert sent.startswith("Ana ") and "Potter" not in sent
    assert sent.endswith(" is a potter")


def test_a_family_name_beats_the_first_names(tmp_path: Path) -> None:
    """Rose is on the list of first names, and here it's the family."""
    assert "Rose" not in _sent("Rose Kelly", tmp_path, "Rose Kelly")[0]


def test_an_address_with_a_family_name_goes_whole(tmp_path: Path) -> None:
    """The name inside it doesn't make "Calle" a label."""
    # arrange
    file = tmp_path / "family"
    file.write_text(FAMILY)
    text = "Calle García"

    def address(_: str) -> list[Span]:
        return [Span(start=0, end=len(text), kind="address")]

    # act
    body = conceal(
        {"messages": [{"role": "user", "content": text}]},
        [family_finder(read_family(file)), address],
        StandIns(b"1"),
    )
    # assert
    assert "Calle" not in json.dumps(body)


@pytest.mark.parametrize("content", [None, "", " \n\n", "de la\n", b"\xff\xfe\x00"])
def test_no_names_no_start(content: str | bytes | None, tmp_path: Path) -> None:
    """Else every surname the model misses goes out and nobody notices."""
    # arrange
    file = tmp_path / "family"
    if isinstance(content, str):
        file.write_text(content)
    if isinstance(content, bytes):
        file.write_bytes(content)
    # act
    with pytest.raises(SystemExit) as stopped:
        read_family(file)
    # assert
    assert str(stopped.value).startswith("family_names: ")
    assert "\n" not in str(stopped.value)


def test_no_setting_no_start() -> None:
    """homecloud forgot it. Here it stops before the name model, which CI doesn't have."""
    # arrange
    config = load_config().model_copy(update={"family_names": None})
    # act and assert
    with pytest.raises(SystemExit, match=r"^family_names: "):
        load_detectors(config)


def test_a_long_page_is_read_quickly() -> None:
    """Every message goes through it, whatever is in it."""
    # arrange
    find = family_finder(frozenset({"zubiri"}))
    pages = ["a'" * 200_000, "a" * 400_000, "'" * 400_000, "Zubiri's " * 40_000]
    start = time.process_time()
    # act
    found = [len(find(page)) for page in pages]
    # assert
    assert found == [0, 0, 0, 40_000]
    assert time.process_time() - start < 15
