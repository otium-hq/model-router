"""Tells first names, which may go to an online model, from surnames, which may not."""

import re
import unicodedata
from pathlib import Path
from typing import Final

TITLES: Final = frozenset(
    "dr doctor mister mr mrs ms miss prof sir herr frau mme jr md iban bic swift ssn dob tel phone fax email".split()  # noqa: SIM905
)
NAME_WORD: Final = re.compile(r"[^\W\d_]+(?:['\u2019.-][^\W\d_]{2,})*")
# "Niamh, José and Mateo" is three people, "Zubiri, Niamh" is one
SWAPPED: Final = re.compile(r"[,/]")
BETWEEN: Final = re.compile(r"[,/&]|(?<=\s)(?:and|y|e)(?=\s)", re.IGNORECASE)


def _plain(word: str) -> str:
    """ "José" and "JOSE" are the same name."""
    letters = unicodedata.normalize("NFKD", word.casefold())
    return "".join(char for char in letters if not unicodedata.combining(char))


_LINES: Final = [
    line
    for line in Path(__file__).with_name("first_names.txt").read_text().splitlines()
    if not line.startswith("#")
]
SURNAMES: Final = frozenset(_LINES[0].split())
FIRST_NAMES: Final = frozenset(" ".join(_LINES[1:]).split())


def _is_known(word: str) -> bool:
    return all(part in FIRST_NAMES for part in _plain(word).split("-"))


def _may_be_first(word: str) -> bool:
    """Reason: in "García López" and in other scripts, the first word is often the surname."""
    return _plain(word) not in SURNAMES and unicodedata.name(word[0], "").startswith(
        "LATIN"
    )


def first_names(value: str) -> set[int]:
    """Where the first names in a found name start.

    Args:
        value: What the name model found, like "Dr. Ana García López"

    Returns:
        The start of each word that's surely a first name. Anything unclear is left out

    """
    # Reason: next to a comma or an initial, the first word may be the surname
    by_list = bool(
        SWAPPED.search(value)
        or re.search(r"(?<!['\u2019])\b[^\W\d_]\b(?!['\u2019])", value)
    )
    cuts = [
        0,
        *(at for cut in BETWEEN.finditer(value) for at in cut.span()),
        len(value),
    ]
    parts = zip(cuts[::2], cuts[1::2], strict=True)
    return {
        start for part in parts for start in _in_one_name(value, *part, by_list=by_list)
    }


def surnames(value: str) -> list[str]:
    """Every word of a found name that has to stay home."""
    known = first_names(value)
    return [w[0] for w in _names_in(value, 0, len(value)) if w.start() not in known]


def _names_in(value: str, start: int, end: int) -> list[re.Match[str]]:
    """Reason: no "Dr.", and no "de la" in "Ana de la Cruz", but all of "ana cruz"."""
    return [
        word
        for word in NAME_WORD.finditer(value, start, end)
        if len(word[0]) > 1
        and word[0].lower() not in TITLES
        and word[0].lower() != "and"
        and (value.islower() or not word[0].islower())
    ]


def _in_one_name(value: str, begin: int, end: int, by_list: bool) -> list[int]:
    names = _names_in(value, begin, end)
    if len(names) < 2:
        # Reason: after "Dr." or "de" comes a surname
        leads = value[begin:].lstrip().startswith(names[0][0]) if names else False
        return [names[0].start()] if leads and _is_known(names[0][0]) else []
    first = names[0]
    if not (_is_known(first[0]) or (not by_list and _may_be_first(first[0]))):
        return []
    known = [first.start()]
    # Reason: the last word is the surname, also in "James Kelly"
    for word in names[1:-1]:
        if not _is_known(word[0]):
            break
        known.append(word.start())
    return known
