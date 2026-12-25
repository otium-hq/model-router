import json

import pytest

from src.redaction.guard import UnseenValueError, check_call

SENT = (
    'My account is number 12. The biller sent {"account": 2914177763, "due": 500}. '
    "Their page says sales@example.org or (212) 555-0147. Maren Halloway pays."
)
HIDDEN = {"account", "number", "person", "email"}


@pytest.mark.parametrize(
    "arguments",
    [
        {"from_account": 12, "to_account": 2914177763, "amount": 50},
        {"from_account": "12", "to_account": "2914 177 763", "amount": "50"},
        {"to": "sales@example.org", "body": "10 percent is 50"},
        {"to": "Sales <SALES@example.org>"},
        {"phone": "+1 212 555 0147"},
        {"accounts": [12, 2914177763]},
        {"account": None, "account_holder": "Maren Halloway"},
        {"account": "", "all_accounts": True},
        {"account_type": "savings"},
        {"page_number": 2, "number_of_people": 4, "max_accounts": 5},
    ],
)
def test_good_call_goes_through(arguments: dict[str, object]) -> None:
    """Sums and rewritten numbers are fine."""
    check_call(json.dumps(arguments), SENT, HIDDEN)


@pytest.mark.parametrize(
    "arguments",
    [
        {"to_account": 1, "amount": 50},
        {"to_account": "1"},
        {"accountNumber": 7},
        {"to": "maren.halloway@post.example"},
        {"command": "mail -s hi maren@post.example"},
        {"text": "call +1 212 555 0199"},
        {"to": [{"address": "maren.halloway@post.example"}]},
    ],
)
def test_value_nobody_mentioned_stops_the_call(arguments: dict[str, object]) -> None:
    """The model made it up, and it would pay or write to a stranger."""
    with pytest.raises(UnseenValueError):
        check_call(json.dumps(arguments), SENT, HIDDEN)


def test_nothing_hidden_nothing_to_check() -> None:
    """Then the model saw the real values, and it's an ordinary call."""
    check_call('{"account": 1, "to": "a@example.org"}', SENT, set())
