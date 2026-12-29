"""First names may go to an online model. Surnames and everything unclear stay home."""

import json

import pytest

from src.redaction.conceal import conceal
from src.redaction.standins import StandIns
from src.redaction.text import Span


def sent(text: str, *names: str) -> str:
    """The message as it leaves the home, if the name model finds these names."""

    def people(page: str) -> list[Span]:
        return [
            Span(start=start, end=start + len(name), kind="person")
            for name in names
            for start in range(len(page))
            if page.startswith(name, start)
        ]

    standins = StandIns(seed=b"chat 1")
    body = conceal(
        {"messages": [{"role": "user", "content": text}]}, [people], standins
    )
    return json.dumps(body, ensure_ascii=False)


@pytest.mark.parametrize(
    "name", ["Niamh", "José", "Lucía", "Mateo", "NIAMH", "Niamh's", "Mary-Kate"]
)
def test_a_lone_first_name_goes_out(name: str) -> None:
    """ "Call Niamh" gives nobody away."""
    assert f"Call {name} now" in sent(f"Call {name} now", name)


@pytest.mark.parametrize(
    "name",
    [
        "Zubiri",
        "García",
        "López",
        "Smith",
        "Johnson",
        "Dr. Taylor",
        "Okonkwo",
        "Зубири",
    ],
)
def test_a_lone_surname_stays_home(name: str) -> None:
    """So does a word that nobody knows."""
    assert name.split()[-1] not in sent(f"Call {name} now", name)


@pytest.mark.parametrize(
    ("name", "stays", "goes"),
    [
        ("Niamh Zubiri", ["Zubiri"], "Niamh "),
        ("Ana García López", ["García", "López"], "Ana "),
        ("María José García", ["García"], "María José "),
        ("Oluwaseyi Okonkwo", ["Okonkwo"], "Oluwaseyi "),
        ("Dr. Niamh O'Brien", ["O'Brien"], "Dr. Niamh "),
        ("Zubiri, Niamh", ["Zubiri"], ", Niamh"),
        ("ZUBIRI/NIAMH", ["ZUBIRI"], "/NIAMH"),
        ("García López", ["García", "López"], ""),
        ("Zubiri J.", ["Zubiri"], " J."),
        ("James Kelly", ["Kelly"], "James "),
        ("niamh zubiri", ["zubiri"], "niamh "),
        ("Niamh Ng", ["Ng"], "Niamh "),
        ("Ana de la Cruz", ["Cruz"], "Ana de la "),
    ],
)
def test_a_full_name_keeps_only_its_first_name(
    name: str, stays: list[str], goes: str
) -> None:
    """ "Niamh Zubiri" becomes "Niamh Moss"."""
    actual = sent(f"Call {name} now", name)

    assert [part for part in stays if part in actual] == []
    assert goes in actual


@pytest.mark.parametrize(
    "names",
    [
        "Niamh, José and Mateo",
        "Niamh, José",
        "Ana y Lucía",
        "Niamh & Mateo",
        "niamh and mateo",
    ],
)
def test_a_list_of_first_names_has_no_surname_in_it(names: str) -> None:
    """The name model sometimes finds them as one."""
    assert f"Call {names} now" in sent(f"Call {names} now", names)


def test_the_first_name_of_somebody_in_the_chat_goes_out_alone() -> None:
    """Also one that's on no list, or the model would see two people."""
    actual = sent(
        "Oluwaseyi Okonkwo wrote. Call Oluwaseyi.", "Oluwaseyi Okonkwo", "Oluwaseyi"
    )

    assert "Call Oluwaseyi." in actual


def test_a_first_name_that_is_somebodys_surname_stays_home() -> None:
    """James Kelly's "Kelly" is a surname, whatever the list says."""
    assert "Call Kelly" not in sent("James Kelly wrote. Call Kelly.", "James Kelly")


def test_a_surname_in_one_place_and_first_in_another_stays_home() -> None:
    """ "okonjo called" can look like a full name."""
    names = ("ada okonjo", "okonjo called", "okonjo")

    assert "okonjo" not in sent("ada okonjo, okonjo called, ask okonjo", *names)
