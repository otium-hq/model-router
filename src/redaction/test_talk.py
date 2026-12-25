"""How people say private things: in turns, corrected, and in words."""

import pytest

from src.redaction.rules import find


def left(text: str) -> str:
    """What stays readable."""
    for span in sorted(find(text), key=lambda span: -span.start):
        text = text[: span.start] + "#" * (span.end - span.start) + text[span.end :]
    return text


@pytest.mark.parametrize(
    ("text", "private"),
    [
        ("(10:02:11) Bo: wifi password?\n(10:02:15) Ana: heron-88-quay", "heron"),
        ("Rep: what is your passport number?\nAna: it's X48291177", "X48291177"),
        ("The wifi password is now Quay!Heron4 (was Dune_Finch7)", "Dune_Finch7"),
        ("password: Quay!Heron4, previously sunflower", "sunflower"),
        ("door code 4471, old one 9023", "9023"),
        ("Password changed from Dune_Finch7 to Quay!Heron4.", "Dune_Finch7"),
        ("Password changed from Dune_Finch7 to Quay!Heron4.", "Quay!Heron4"),
        ("ATTENDEE;CN=Ana Belcourt;ROLE=CHAIR:mailto:x", "Belcourt"),
        ("the password on the old laptop is Reed_902, on the new one Sedge!41", "Reed"),
        (
            "the password on the old laptop is Reed_902, on the new one Sedge!41",
            "Sedge",
        ),
        ("the tv's password is still buttercup", "buttercup"),
        ("password? I think it's 'foggy lantern'", "foggy"),
        ("password for the cam is Reed_902, I changed it (was Sedge!41)", "Sedge"),
        ("set the camera password to buttercup", "buttercup"),
        ("Reed_902 is the password for the cam", "Reed"),
        ("371 640 is your Fernbank login code", "371"),
        ("the cvc of the grey card is 725", "725"),
        ("the code for the shed door is 8315, for the bike shed 6204", "6204"),
        ('{"street": "Birkenallee", "zip": "04109"}', "Birkenallee"),
        ('{"street": "Birkenallee", "zip": "04109"}', "04109"),
        ("<td>Property</td>\n<td>9 Cedar Rise</td>", "Cedar"),
        ("ADR;TYPE=WORK:;;9 Cedar Rise;Yarrowby;;YO1 7HH;UK", "YO1 7HH"),
        (
            "Email\nida@example.org\nPassword\nseagrass\nRouter password\nmarigold\n",
            "seagrass",
        ),
        (
            "Email\nida@example.org\nPassword\nseagrass\nRouter password\nmarigold\n",
            "marigold",
        ),
        ("明日、佐伯さんに電話して", "佐伯"),
    ],
)
def test_a_value_is_hidden_however_it_is_said(text: str, private: str) -> None:
    """The label and the value are rarely side by side in a chat."""
    assert private not in left(text)


@pytest.mark.parametrize(
    "text",
    [
        "Agent: what's your password policy?\nCaller: rotate it often",
        "Bo: did the token refresh?\nAna: yes, it works",
        "The meeting is now on 9 June 2027 (was 2 June 2027)",
        "password is required, was optional",
        "the first of June 2027 works",
        "お客様に連絡してください",
        "the password manager is great",
        "Password\nUsername\nRemember me",
        "is your password expired?",
        "the city: Oslo",
        "email address: see the footer",
        "subject=CN=api.example.com",
    ],
)
def test_ordinary_talk_stays(text: str) -> None:
    """The model needs it to help."""
    assert left(text) == text
