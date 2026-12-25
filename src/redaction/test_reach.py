"""Label layouts, private values in {braces}. layouts.txt holds more of them, \\n for a line break."""

from pathlib import Path

import pytest

from src.redaction.rules import find

# text with the private value in {braces}
REACH = [
    # passwords
    "the password on the upstairs printer is {Tarn_4482}, on the one in the shed {moss!Gate7}",
    "Nora's laptop password is still {marigold}",
    "the NAS password was {thunderstorm} until last week",
    "guest wifi password is just {pineapple}, all one word",
    "What's the alarm password?\nIt's '{velvet hammer}' I think",
    "password for the streaming box: {Lark-Penny-30}",
    "I set the router's admin password to {copperkettle}",
    "New password for the garage tablet is now {Fen!Row22} (was {Osprey_19})",
    "the shared password, the one for the printer, is {Bramble#5}",
    "{Quartz+Lily9} is the password for the backup drive",
    "das WLAN-Passwort ist {Apfelbaum}",
    "la contraseña del wifi es {girasol88}",
    "le mot de passe de la box est {tournesol}",
    "password (written on the fridge) = {Heath.71}",
    "| device | password |\n|---|---|\n| tv | {lanternfish} |",
    "<tr><td>Password</td><td>{Gorse&Thyme4}</td></tr>",
    "Mum: is the password still {bluebell}?",
    "the zip file's password will be {Marsh=12Hen}",
    "passphrase for the vault: {river stone ladder moon}",
    "The old password, which nobody changed, was {Kestrel^6}",
    # one-time and door codes
    "{883 104} is your one-time login code",
    "{552901} is your Northwind verification code. Don't share it",
    "use {7741} as the PIN when you call",
    "the code for the front gate is {4096}, for the side gate {5117}",
    "enter the one-time code we sent to your phone, {330 918}, within ten minutes",
    "PIN on the blue card: {8802}",
    "My voicemail PIN changed, it's {6610} now",
    "Your sign-in code: {G-448120}",
    "Security code from the bank is {907 335}",
    "the alarm code at my parents' place is {2719}",
    "Ana: what's the door code?\nBo: {4471}#",
    "Dein Einmalcode lautet {771 204}",
    # card codes
    "the three digits on the back, the cvv, are {914}",
    "security code on the back of the visa is {337}",
    "exp 04/29, cvc {208}",
    "CVV for the blue one is {551} and for the black one {662}",
    "{419} is the security code",
    "card code (back): {286}",
    # addresses
    '{{"street": "{88 Pinegrove Walk}", "postalCode": "{97301}"}}',
    "name,street,city\nAna,{14 Quarry Lane},{Bend}",
    "| tenant | street |\n|---|---|\n| Bo | {Heronweg 12} |",
    "<td>Property</td><td>{302 Saltmarsh Road}</td>",
    "ADR;TYPE=HOME:;;{77 Lower Mill Street};{Salem};OR;{97302};USA",
    "address: {5 Wren Court, Flat 2}",
    "Postcode: {LS6 2QT}",
    "PLZ: {10437}",
    "shipping_address={19 Foxglove Close}",
    'zip = "{60614-2201}"',
    "Dirección: {Calle Olmo 45, 3B}",
]
CALM = [
    "the password is wrong again",
    "your password is required to continue",
    "password was correct, but the code was not",
    "is the password still working?",
    "the password is case sensitive",
    "password was changed yesterday",
    "The password is not stored anywhere",
    "the password is the same as before",
    "passwords are hashed with argon2",
    "the exit code of the second step is 137",
    "error code 5012 means the disk is full",
    "the source code in lines 4100 to 4200 is dead",
    "ip address: 10.0.0.14",
    "zip: backup-2027.zip",
    '{"city": "Lisbon", "temp": 21}',
    "The property market in 2027 is slow",
    "main street is closed on Friday",
    "address: 0x7ffe4410",
    "what was the city called?",
    "pin the version to 4.1.0",
]


def _parse(marked: str) -> tuple[str, list[tuple[int, int]]]:
    """Take out the braces, and say where the private values are."""
    spots: list[tuple[int, int]] = []
    text, start = "", 0
    for char in marked.replace("{{", "\x01").replace("}}", "\x02"):
        if char == "{":
            start = len(text)
        elif char == "}":
            spots.append((start, len(text)))
        else:
            text += {"\x01": "{", "\x02": "}"}.get(char, char)
    return text, spots


def _lines(name: str) -> list[str]:
    text = Path(__file__).with_name(name).read_text()
    return [line.replace("\\n", "\n") for line in text.splitlines()]


@pytest.mark.parametrize("marked", [*REACH, *_lines("layouts.txt")])
def test_the_label_reaches_its_value(marked: str) -> None:
    """Every letter and digit of it."""
    text, spots = _parse(marked)
    covered = {i for span in find(text) for i in range(span.start, span.end)}
    left = [
        text[start:end]
        for start, end in spots
        if any(text[i].isalnum() and i not in covered for i in range(start, end))
    ]
    assert left == []


@pytest.mark.parametrize("text", [*CALM, *_lines("harmless.txt")])
def test_talk_about_labels_stays(text: str) -> None:
    """A label isn't always followed by a secret."""
    assert [text[span.start : span.end] for span in find(text)] == []
