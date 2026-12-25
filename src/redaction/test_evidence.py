"""What stays of a find once the words around it are left out."""

import pytest

from src.redaction.evidence import values_at


@pytest.mark.parametrize(
    ("text", "found", "hidden"),
    [
        ('{"path": "/home/node/.openclaw/a.json"}', '"/home/node/', []),
        ("12 Elm Road, see /home/node/orders.json", None, ["12 Elm Road, see"]),
        ("12 Elm Road (~/notes/garden.md)", None, ["12 Elm Road"]),
        ("/srv/a.json, 12 Elm Road", None, ["12 Elm Road"]),
        ('{"home": "12 Elm Road"}', '"12 Elm Road', ["12 Elm Road"]),
        ('12 Elm Road "Rose Cottage"', None, ['12 Elm Road "Rose Cottage"']),
        ("14/2 Elm Road", None, ["14/2 Elm Road"]),
        ("Flat 3/B, 12 Elm Road", None, ["Flat 3/B, 12 Elm Road"]),
        ("/scans/12-elm-road.pdf", None, ["/scans/12-elm-road.pdf"]),
        ("/scans/12 Elm Road.pdf", None, ["/scans/12 Elm Road.pdf"]),
        ("/scans/Elm Road 12.pdf", None, ["/scans/Elm Road 12.pdf"]),
    ],
)  # fmt: skip
def test_a_file_path_is_no_address(
    text: str, found: str | None, hidden: list[str]
) -> None:
    """The quote before it went too, and the model couldn't read the tool's answer."""
    # arrange
    start = text.index(found or text)
    end = start + len(found or text)
    # act
    actual = [
        text[first:last] for first, last in values_at(text, start, end, "address")
    ]
    # assert
    assert [value for value in actual if any(map(str.isalpha, value))] == hidden
