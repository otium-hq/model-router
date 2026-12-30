"""One-time codes expire and birth dates are needed whole, so the model may see them. All else stays hidden."""

import pytest

from src.redaction.conceal import Body, conceal
from src.redaction.rules import find
from src.redaction.standins import StandIns
from src.redaction.text import Span


def _sent(text: str) -> str:
    chat: Body = {"messages": [{"role": "user", "content": text}]}
    return str(conceal(chat, [find], StandIns(seed=b"chat 1")))


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Your one-time PIN is 640275", "640275"),
        ("883 104 is your one-time login code", "883 104"),
        ("Your verification code is: 640 275. Don't share it", "640 275"),
        ("552901 is your Northwind verification code", "552901"),
        ("OTP 204-881", "204-881"),
        ("Google verification code: G-640275", "G-640275"),
        ("Your code is 204881. It expires in 10 minutes.", "204881"),
        ("Use code 204881 to sign in", "204881"),
        ("Dein Einmalcode lautet 771 204", "771 204"),
        ("parcel locker pickup code 771093", "771093"),
        ("your delivery code is 4471", "4471"),
        ("one-time passcode for the transfer to the plumber is 204881", "204881"),
    ],
)
def test_one_time_code_goes_out(text: str, code: str) -> None:
    """The model has to type it somewhere, and in ten minutes it's worth nothing."""
    assert code in _sent(text)


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("the birthday girl's door code is 12-04-71", "12-04-71"),
        ("Ida, born 14 03 1959, member no 88213345", "88213345"),
        ("born 14 March 1959, SSN 536-90-4399", "536-90-4399"),
        ("birth certificate number 14031959", "14031959"),
        ("born 311280-888Y", "888Y"),
        ("the door code is 4471", "4471"),
        ("alarm PIN 5093", "5093"),
        ("my code is 604918", "604918"),
        ("card verification code 6041", "6041"),
        ("verification code on the back of the card: 6041", "6041"),
        ("security code 6041", "6041"),
        ("backup verification code 7710-9324", "7710-9324"),
        ("2fa recovery code: 77109324", "77109324"),
        ("access code: 295811", "295811"),
        ("door code 4471, verification code 640275", "4471"),
        ("Verification code 640275\nPIN: 5093", "5093"),
        ("the door code is 4471. Your parcel arrives in 10 minutes", "4471"),
        ("one-time code 640275, and the PIN of my phone is 640275", "640275"),
        ("Your PIN is 5093. Your verification code expires in 10 minutes", "5093"),
        ("one-time password: Tarn_4482", "Tarn_4482"),
        ("OTP sent to +44 7700 900418", "900418"),
        ("verification code for account 88372019 is on its way", "88372019"),
    ],
)
def test_any_other_code_stays_hidden(text: str, code: str) -> None:
    """A door code works for years."""
    assert code not in _sent(text)


def test_birth_date_goes_out() -> None:
    """Asked for the age or a reminder without it, the model makes a date up."""
    text = "Patient code: 5093\nDOB: 14 03 1959\nPIN 4471"

    actual = _sent(text)

    assert "DOB: 14 03 1959" in actual.replace("\\n", " ")
    assert "5093" not in actual


@pytest.mark.parametrize("language", ["Spanish", "español", "English"])
def test_the_language_to_speak_is_nobodys_address(language: str) -> None:
    """Hidden, the model answers in the wrong one."""
    text = f"- Language: {language}"
    found = Span(start=12, end=len(text), kind="address")
    chat: Body = {"messages": [{"role": "user", "content": text}]}

    actual = conceal(chat, [lambda _: [found]], StandIns(seed=b"chat 1"))

    assert text in str(actual)
