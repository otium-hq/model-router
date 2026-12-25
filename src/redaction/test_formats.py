"""The published list holds: rules alone hide every listed format, in every way people write it."""

import itertools
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from pydantic import BaseModel, ConfigDict

from src.redaction.not_covered import without_not_covered
from src.redaction.rules import find


class Format(BaseModel):
    """One entry of the published list."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    label: str
    kind: str
    samples: list[list[str]]
    labelled: bool = False
    exact: bool = False
    fixed: bool = False


FORMATS = [
    Format(**entry)
    for entry in yaml.safe_load(
        (Path(__file__).parent / "formats.yml").read_text(encoding="utf-8")
    )
]
DATES = """14/03/1987|14.03.1987|14-03-1987|1987-03-14|1987/03/14|19870314|3/14/87|14 March 1987|March 14, 1987
Mar 14th 1987|14-Mar-1987|14 de marzo de 1987|14 mars 1987|14. März 1987|14 marzo 1987|14 de março de 1987
14 maart 1987|1er mai 1987|2 Dez. 1987|14 03 1987|14031987""".replace(
    "\n", "|"
).split(
    "|"
)
BORN_BEFORE = """born|Born on|date of birth:|DOB:|D.O.B.|dob|birthday is|bday|nació el|nacida el|fecha de nacimiento:
né le|née le|date de naissance :|geb.|geboren am|Geburtsdatum:|nato il|data di nascita|nascido em
data de nascimento:|geboren op|geboortedatum|{"birthDate": "|{"birth_date": "|{"dateOfBirth": "|{"fechaNacimiento": "
{"geburtsdatum": "|{"dateNaissance": "|{"dob": "|?birth_date=""".replace(
    "\n", "|"
).split(
    "|"
)
BORN_AFTER = [
    "is when I was born",
    "is my birthday",
    "(birthday)",
    "is her date of birth",
    "es mi cumpleaños",
    "ist mein Geburtstag",
]
PASSWORDS = [
    "DB_PASSWORD=%s",
    "password: %s",
    '{"dbPassword": "%s"}',
    "the password is %s",
    "wifi is Salt, pass %s",
    "postgres://app:%s@db.internal/x",
    "Passwort: %s",
    "contraseña: %s",
    "mot de passe : %s",
    "api_key: %s",
    "clientSecret = '%s'",
]
HARMLESS = """order #48213 shipped|created_at: 1798034400123|[1798034400123] done|size: 104857600|104857600 bytes free
found 1284000 rows|Samsung SM-S928B|commit 9f3c21ab77de|sha 5f2b9c1177aa0e4d3c21ab77de9f3c21ab77de00
3f2504e0-4f89-11d3-9a0c-0305e82c3301|sha256:5f2b9c1177aa0e4d3c21|version 2026.12.23.1042|host 192.168.100.200
listening on 18789|at 46.1879, -123.8313|total 2847000 USD|$12,847,000.00|a city of 8804190 people|2026-12-23T10:15:00Z
20261223101500|TP 202 on 2027-05-13|sensor.temp_28374651|form 1040-SR for 2026|took 1523400012 ns|error code 40413
exit code 1370|the birth rate in 2019 fell|meeting 14/03/2027|created: 20270314|invoice of 14 March 2027
password is required|pass the salt please|status code 5000|a code of conduct|the account is open|my passport expired
the insurance covers 80 percent|ICD code M51.26|RFC 6335 says so|REV:20261130T081500Z|deadline 20261130T081500|zip code 97103|resize to 1200x2000|in 2024 insurance rates rose|2019 passport renewal rules""".replace(
    "\n", "|"
).split(
    "|"
)


def hidden(text: str, value: str) -> bool:
    """Every letter and digit of the value is inside some found span."""
    start = text.index(value)
    covered = {i for span in find(text) for i in range(span.start, span.end)}
    return all(
        i in covered or not text[i].isalnum() for i in range(start, start + len(value))
    )


def spellings(entry: Format) -> Iterator[str]:
    """Each sample with every separator, and in lower case."""
    for chunks in entry.samples:
        for separator in (
            [""] if entry.fixed or len(chunks) == 1 else ["", " ", ".", "-"]
        ):
            value = separator.join(chunks)
            yield from [value] if entry.exact else {value, value.lower()}


def contexts(entry: Format, value: str) -> Iterator[tuple[str, str]]:
    """The text around it: a sentence, its end, JSON, field names, a URL."""
    words = entry.label.replace("-", " ").split()
    snake = "_".join(words)
    camel = "partner" + "".join(word.title() for word in words)
    in_url = value.replace(" ", "%20")
    yield f"my {entry.label} is {value}, ok", value
    yield f"{entry.label.upper()}: {value}.", value
    yield f'{{"{camel}": "{value}"}}', value
    yield f'{{"{snake}_number": "{value}", "n": 1}}', value
    yield f"https://x.example/a?{snake}={in_url}&p=1", in_url
    is_number = value.isdigit() and value[0] != "0"
    if is_number:
        yield f'{{"{camel}": {value}}}', value
    # Reason: 47.1830265 with nothing next to it is a decimal
    if entry.labelled or (value.count(".") == 1 and value.replace(".", "").isdigit()):
        return
    yield f"note {value} ok", value
    yield f"it was {value}.", value
    yield f'["{value}"]', value
    yield f"line\\n{value}\\nline", value
    yield f"https://x.example/find?q={in_url}", in_url
    if is_number:
        yield f'{{"x": {value}}}', value


@pytest.mark.parametrize("entry", FORMATS, ids=lambda entry: entry.name)
def test_listed_format_is_hidden(entry: Format) -> None:
    """No listed format slips through in any variant."""
    missed = [
        text
        for value in spellings(entry)
        for text, spelled in contexts(entry, value)
        if not hidden(text, spelled)
    ]

    assert missed == []


def test_birth_date_stays_whole() -> None:
    """Every birth word with every way to write a date. Half a made-up date gives a wrong age."""
    texts = [
        f"note {word}{'' if word[-1] in '\"=' else ' '}{date}, ok"
        for word, date in itertools.product(BORN_BEFORE, DATES)
    ] + [f"{date} {word}" for word, date in itertools.product(BORN_AFTER, DATES)]

    changed = [text for text in texts if without_not_covered(text, find(text))]

    assert changed == []


@pytest.mark.parametrize("setting", PASSWORDS)
def test_password_is_hidden_next_to_its_name(setting: str) -> None:
    """A password goes with its name, whatever the language."""
    passwords = ["Tr0ub4dor-and-3-geese", "teal-otter-parade-9", "hunter2!", "Xk9$mQ2z"]

    missed = [value for value in passwords if not hidden(setting % value, value)]

    assert missed == []


@pytest.mark.parametrize("text", HARMLESS)
def test_harmless_text_stays(text: str) -> None:
    """The model needs sizes, times, versions and hashes to work."""
    assert [text[span.start : span.end] for span in find(text)] == []
