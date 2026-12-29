"""The rules stay fast on text built to slow them down."""

import time

import pytest

from src.redaction.rules import find
from src.redaction.secrets import keys

HOSTILE = [
    "1",
    "1 ",
    "a",
    "a1",
    "a1-",
    " ",
    "a.",
    "+1",
    "<",
    "J-",
    "born ",
    "code ",
    "passport is ",
    "key=",
    "14/03/1987 ",
    "hf_",
    "abandon ",
    "seed phrase: ",
    "ABCD ",
    "a4:",
    "bc1q",
    "street\t",
    "password is ",
    "password for ",
    "1234 is ",
    "code 1234 on the ",
    "ADR:a;",
]


def test_hostile_text_does_not_hang() -> None:
    """One crafted web page must not freeze every chat in the home."""
    texts = [(piece * 20_000)[:20_000] for piece in HOSTILE]

    # Reason: only our own computing time, or a busy computer fails this
    started = time.process_time()
    for text in texts:
        find(text)
    seconds = time.process_time() - started

    assert seconds < 90


def test_run_of_key_prefixes_costs_no_more_when_longer() -> None:
    """Twice the text, about twice the time."""
    seconds = []
    for size in (10_000, 40_000):
        started = time.process_time()
        keys("hf_" * (size // 3))
        seconds.append(time.process_time() - started)

    assert seconds[1] < 10 * seconds[0]


def test_private_key_block_is_hidden() -> None:
    """Whole, inside JSON, or cut off before its end line."""
    body = "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUFAKEFAKE"
    texts = [
        f"{before}-----BEGIN {name}PRIVATE KEY-----{newline}{body}{after}"
        for name in ("", "RSA ", "OPENSSH ", "EC ", "ENCRYPTED ")
        for newline in ("\n", "\\n", " ")
        for before in ("", 'key: "', '{"key": "')
        for after in ("", f"{newline}-----END {name}PRIVATE KEY-----")
    ]

    missed = [
        text
        for text in texts
        if not any(
            span.start <= text.index(body) and span.end >= text.index(body) + len(body)
            for span in find(text)
        )
    ]

    assert missed == []


@pytest.mark.parametrize(
    "text",
    [
        "the header Authorization: Bearer {}",
        "curl -H 'Authorization: Bearer {}' https://api.example.com",
        '{{"Authorization": "Bearer {}"}}',
        "authorization: Basic {}",
        "Authorization: token {}",
        "Authorization: {}",
        "use bearer {} for the API",
        "Proxy-Authorization: Bearer {}",
    ],
)
def test_authorization_header_is_hidden(text: str) -> None:
    """Any token after an authorization word, whatever its shape."""
    value = "tok_9fK2mQ7xLw4Rt8Zb"
    filled = text.format(value)
    start = filled.index(value)

    spans = find(filled)

    covered = {i for span in spans for i in range(span.start, span.end)}
    assert covered >= set(range(start, start + len(value)))


@pytest.mark.parametrize(
    "text",
    [
        "send the Authorization: Bearer header",
        "a bearer of good news arrived",
        "Authorization: Bearer $TOKEN",
        "basic authorization is required for this",
    ],
)
def test_talk_about_authorization_stays(text: str) -> None:
    """No token, nothing to hide."""
    assert find(text) == []


def test_authorization_value_needs_no_digit() -> None:
    """After the header's colon, a short all-letter key counts too."""
    assert [span.kind for span in find("Authorization: Bearer correcthorse")] == [
        "secret"
    ]


@pytest.mark.parametrize(
    "text",
    [
        "AWS_ACCESS_KEY_ID={0}\nAWS_SECRET_ACCESS_KEY={1}\nRESTIC_PASSWORD={2}\n",
        "export AWS_ACCESS_KEY_ID='{0}' AWS_SECRET_ACCESS_KEY='{1}' RESTIC_PASSWORD='{2}'",
        '{{"access_key_id": "{0}", "secret_access_key": "{1}", "restic_password": "{2}"}}',
        "keyID: {0}\napplicationKey: {1}\nrepository password: {2}",
        "Access key: {0}\nSecret key: {1}\nBackup password: {2}",
    ],
)
def test_pasted_recovery_sheet_is_hidden(text: str) -> None:
    """These three open a customer's whole backup."""
    values = (
        "005fake0a1b2c3d0000000001",
        "exampleSecret/abc+123",
        "correct-horse-battery",
    )
    filled = text.format(*values)

    covered = {i for span in find(filled) for i in range(span.start, span.end)}

    missed = [
        value
        for value in values
        if not covered
        >= set(range(filled.index(value), filled.index(value) + len(value)))
    ]
    assert missed == []
