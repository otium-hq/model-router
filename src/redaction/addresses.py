"""Streets, postal codes and towns where a field, a column or a vCard names them. In a sentence it's up to the model."""

import re
from collections.abc import Iterator
from typing import Final

from src.redaction.checks import count_digits, count_letters
from src.redaction.near import cells_under
from src.redaction.text import CAMEL_START, Span

STREET: Final = (
    r"line[ _-]?[12]|street(?: (?:and|&) number)?(?:[ _-]?(?:address|name|line))?[ _-]?\d?|(?:(?:home|shipping|billing|mailing|delivery|postal|residential|full)[ _-]?)?addr(?:ess)?(?:[ _-]?line)?[ _-]?\d?"
    r"|stra(?:ß|ss)e|\w{0,14}(?:anschrift|adresse)|direcci[oó]n|domicilio|calle|indirizzo|endere[cç]o|rue"
)
ZIP: Final = (
    r"zip(?:[ _-]?code)?|post(?:al)?[ _-]?code|plz(?:[ /]+ort)?|postleitzahl|c[oó]digo[ _-]?postal|code[ _-]?postal|cep"
)
TOWN: Final = r"city|town|stadt|ciudad|ville|citt[aà]|cidade"
IS: Final = r"(?:[\"']?\]?\s{0,3}[:=]\s{0,3}[\"']?|>)"
CELL: Final = (
    r"\s{0,3}(?:</(?:t[dh]|dt|b|strong|span)>\s{0,20}(?:</?[a-z]{1,8}[^<>]{0,60}>\s{0,20}){1,3}|\| {0,20})"
)
NO_START: Final = (
    r"(?<!ip[ _-])(?<!mac[ _-])(?<!mail[ _-])(?<!web[ _-])(?<!wallet[ _-])(?<!memory[ _-])"
)
ZIP_VALUE: Final = r"(?=[^\n]{0,8}\d)[A-Z0-9]{2,6}(?:[ -][A-Z0-9]{2,4})?(?![\w.-])"
LINE: Final = r"[^\n|<>\"@={}\[\]]{3,100}"


def _field(name: str, value: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?i){CAMEL_START}{NO_START}(?:{name})(?:{IS}|{CELL})(?P<value>{value})"
    )


STREET_FIELD: Final = _field(
    rf"{STREET}|property|(?:ship|deliver|bill|send|mail)(?:ed|ing)?[ _-]?to|lives at|residence",
    LINE,
)
# On a line of its own, with the address under it
STREET_BELOW: Final = re.compile(
    rf"(?im)^[ \t]{{0,8}}(?:home|shipping|billing|mailing|delivery|postal|residential|street)[ _-]?address:?[ \t]{{0,8}}\n[ \t]{{0,8}}(?P<value>{LINE})"
)
ZIP_FIELD: Final = _field(ZIP, ZIP_VALUE)
TOWN_FIELD: Final = _field(TOWN, r"[^\W\d_][^\n|<>\",;:={}]{1,40}")
COLUMNS: Final = tuple(
    re.compile(rf"(?i){CAMEL_START}{NO_START}(?P<label>{name})(?![a-z])")
    for name in (STREET, ZIP, TOWN)
)
VCARD: Final = re.compile(
    r"(?im)^(?:item\d\.)?ADR[^:\n]{0,80}:(?P<value>[^\n]{3,200})$"
)
# Reason: an IP address, a link or a memory address isn't where someone lives
MACHINE: Final = re.compile(r"(?i)\d+\.\d+\.\d+\.\d+|0x[0-9a-f]+|\w+://|::|localhost")
NEARBY: Final = 200


def _is_place(value: str) -> bool:
    return count_letters(value) > 2 and not MACHINE.match(value.strip())


def _parts(text: str, start: int, end: int) -> Iterator[tuple[int, int]]:
    """A vCard's address is split by semicolons. The last part is the country."""
    for part in re.finditer(r"[^;\\\r]{3,}", text[start:end]):
        if start + part.end() < end or ";" not in text[start:end]:
            yield start + part.start(), start + part.end()


def addresses(text: str) -> list[Span]:
    """Every address a field or a column heading gives away."""
    found = [
        match.span("value")
        for pattern in (STREET_FIELD, STREET_BELOW)
        for match in pattern.finditer(text)
        if _is_place(match["value"])
        and (count_digits(match["value"]) or "street" in match[0].lower())
    ]
    found += [match.span("value") for match in ZIP_FIELD.finditer(text)]
    for card in VCARD.finditer(text):
        found += _parts(text, *card.span("value"))
    streets, zips, towns = (list(cells_under(text, label)) for label in COLUMNS)
    found += [cell for cell in streets if _is_place(text[slice(*cell)])]
    found += [cell for cell in zips if count_digits(text[slice(*cell)]) > 2]
    # Reason: "city": "Lisbon" in a weather report says nothing, next to a street it does
    towns += [match.span("value") for match in TOWN_FIELD.finditer(text)]
    found += [
        town
        for town in towns
        if any(abs(town[0] - other[0]) < NEARBY for other in found)
    ]
    return [Span(start=start, end=end, kind="address") for start, end in found]
