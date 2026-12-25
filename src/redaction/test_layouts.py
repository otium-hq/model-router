"""A label counts as near its value in every layout: before, after, tables, markup, wrapped lines."""

import pytest

from src.redaction.rules import find
from src.redaction.test_formats import FORMATS, Format, hidden

LAYOUTS = {
    "table row": "| p1 | {label} | {value} | ok |",
    "csv row": '"{label}";"{value}";1',
    "tsv row": "{label}\t{value}\tok",
    "xml attribute": '<item name="{label}">{value}</item>',
    "xml tag": "<{tag}>{value}</{tag}>",
    "html cells": "<td>{label}</td><td>{value}</td>",
    "markdown": "* {label} — **{value}**",
    "in brackets after": "{value} ({label})",
    "in brackets, more words": "{value} (his other {label})",
    "dash after": "{value} - {label}",
    "is my": "{value} is my {label}",
    "line above": "{label}\n{value}\nnext",
    "line above, colon": "{label}:\n   {value}\nnext",
    "dotted leader": "{label} . . . . . . . . . {value}",
    "wide gap": "{label}                    {value}",
    "with no.": "{label} no. {value}",
    "with #": "{label} #{value}",
    "with a note": "{label} (primary): {value}",
    "for someone": "{label} for Ana: {value}",
    "table header": "| name | {label} | city |\n|---|---|---|\n| Ana | {value} | Salem |\n| Bo | n/a | Bend |",
    "csv header": "name,{label},city\nAna,{value},Salem",
    "tsv header": "name\t{label}\tcity\nAna\t{value}\tSalem",
    "name and value": '{{"name": "{label}", "value": "{value}"}}',
}
INVISIBLE = {"zero width": "\u200b", "soft hyphen": "\u00ad", "word joiner": "\u2060"}


def _values(entry: Format) -> list[str]:
    separators = [""] if entry.fixed else ["", " ", "-"]
    return [
        separator.join(chunks) for chunks in entry.samples for separator in separators
    ]


@pytest.mark.parametrize("layout", LAYOUTS.values(), ids=LAYOUTS)
def test_label_is_near_in_every_layout(layout: str) -> None:
    """Every listed format, next to its label, in this layout."""
    missed = [
        text
        for entry in FORMATS
        for value in _values(entry)
        if not hidden(
            text := layout.format(
                label=entry.label, tag=entry.label.replace(" ", "_"), value=value
            ),
            value,
        )
    ]

    assert missed == []


@pytest.mark.parametrize("mark", INVISIBLE.values(), ids=INVISIBLE)
def test_invisible_characters_do_not_hide_a_value(mark: str) -> None:
    """PDFs and web pages leave these inside numbers."""
    labelled = [
        (
            f"my {entry.label} is {value[:3]}{mark}{value[3:]}, ok",
            value[:3] + mark + value[3:],
        )
        for entry in FORMATS
        for value in _values(entry)
        if len(value) > 4
    ]

    missed = [text for text, value in labelled if not hidden(text, value)]

    assert missed == []


def test_wrapped_line_does_not_hide_a_card_or_iban() -> None:
    """Text copied from a PDF breaks long numbers across lines."""
    texts = [
        ("pay with 4012 8888\n8888 1881 please", "4012 8888\n8888 1881"),
        ("IBAN NL61 INGB\n  0417 1643 00", "NL61 INGB\n  0417 1643 00"),
        ("policy HO-3391-\n204-B", "HO-3391-\n204-B"),
        ("policy terms 2026\n44719082", "44719082"),
        ("member since 2026\n5519 20384", "5519 20384"),
        ("member since 2026\n5519", "5519"),
    ]

    missed = [text for text, value in texts if not hidden(text, value)]

    assert missed == []


@pytest.mark.parametrize(
    "text",
    [
        "| account | status |\n|---|---|\n| checking | open |",
        "policy: see page 12",
        "the claim (filed in May) is open",
        "account - 2 of 5 done",
        "name,claim,count\nAna,none,1284000",
        "p2 | policy terms 2026\np3 | hospital report",
    ],
)
def test_label_without_a_value_hides_nothing(text: str) -> None:
    """A label alone is no reason to hide what's around it."""
    assert [text[span.start : span.end] for span in find(text)] == []


@pytest.mark.parametrize(
    "text",
    [
        # an IBAN by shape and checksum, but too long for its country
        "sha256:ae25735a52935ae085c7a436bbf0e001ee",
        "100644 ae3262659cd77073e6e5ec507d616b76fdaa11bb 0\tdocs/rules.md",
        "https://web.archive.org/web/20131202033527/https://example.com",
        "100644 1b0d73e59a3bfa07ea007469bca01f939ae454aa 0\tsrc/us_passport.py\n"
        "100644 8144d4e23db764484b1a323e4370bf58be00b3aa 0\tsrc/pipe.py\n",
        "100644 1b0d73e59a3bfa07ea007469bca01f939ae454aa 0\tsrc/token_pipe.py\n"
        "100644 8144d4e23db764484b1a323e4370bf58be00b3aa 0\tsrc/engine.py\n",
    ],
)
def test_real_tool_output_stays(text: str) -> None:
    """Hashes, archive links and git listings."""
    assert [text[span.start : span.end] for span in find(text)] == []


@pytest.mark.parametrize(
    "text",
    [
        "`vpnctl login --user oskar --password PASSWORD`. My password is below.",
        "mysql -u root --password=YOUR_PASSWORD",
        'export API_KEY="API_KEY"',
        "how to change a password\n1. open Settings\n2. pick Security",
        "3 tests pass, 12 skipped",
        "see password-reset-2 and token_pipe3.py",
        "forgot my password - 2nd time this week",
    ],
)
def test_placeholder_for_a_password_stays(text: str) -> None:
    """Else the model sees two different passwords and won't pick one."""
    assert [text[span.start : span.end] for span in find(text)] == []


@pytest.mark.parametrize("password", ["PASSWORD1", "Password`x", "YOUR_PASSWORD!7"])
def test_password_like_a_placeholder_is_hidden(password: str) -> None:
    """Only the bare word is a placeholder."""
    assert hidden(f"--password={password}", password)


def test_every_labelled_column_is_hidden() -> None:
    """Two labels in one header, two columns to hide."""
    text = "name,passport,policy\nAna,X48291,HO-3391\nBo,X48292,HO-3392"

    missed = [
        value
        for value in ("X48291", "X48292", "HO-3391", "HO-3392")
        if not hidden(text, value)
    ]

    assert missed == []


def test_mistyped_iban_is_hidden() -> None:
    """Still private, even though its checksum fails."""
    text = "send it to DE89 3704 0044 0532 0130 01 today"

    assert hidden(text, "DE89 3704 0044 0532 0130 01")
