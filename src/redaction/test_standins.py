import re

import pytest

from src.redaction.checks import luhn
from src.redaction.identity import SHAPES
from src.redaction.standins import WORDS, StandIns
from src.redaction.valid import is_valid_iban


def fresh(text: str = "") -> StandIns:
    """Stand-ins for one conversation."""
    return StandIns(seed=b"chat 1", text=text)


@pytest.mark.parametrize(
    ("value", "kind", "shape"),
    [
        ("niamh.zubiri@home.ie", "email", r"[a-z]+\d{3}@example\.net"),
        ("+353 85 123 4567", "phone", r"\+353 000 \d{3} \d{4}"),
        ("0044 7700 900418", "phone", r"\+44 000 \d{3} \d{4}"),
        ("+390655501234", "phone", r"\+39 000 \d{3} \d{4}"),
        ("+1 312 736 5000", "phone", r"\+1 [2-9]\d\d 555 01\d\d"),
        ("212 736 5000", "phone", r"[2-9]\d\d 555 01\d\d"),
        ("(212) 736-5000", "phone", r"\([2-9]\d\d\) 555-01\d\d"),
        ("35385123456", "phone", r"1[2-9]\d\d55501\d\d"),
        ("4111 1111 1111 1111", "card", r"4\d{3} \d{4} \d{4} \d{4}"),
        ("DE89 3704 0044 0532 0130 00", "account", r"DE\d\d( \d{4}){4} \d\d"),
        ("8820417736", "account", r"[1-9]\d{9}"),
        ("3391", "account", r"[1-9]\d{3}"),
        ("HO-339182-B", "account", r"[A-Z]{2}-\d{6}-[A-Z]"),
        ("123-45-6789", "government_id", r"9\d\d-[0-4]\d-\d{4}"),
        ("pa$s`w0rd!x", "secret", r"[A-Za-z0-9]{11}"),
    ],
)
def test_stand_in_looks_like_the_value(value: str, kind: str, shape: str) -> None:
    """Else models refuse it, or make up their own."""
    stand_in = fresh().hide(value, kind)

    assert re.fullmatch(shape, stand_in)
    assert stand_in != value


def test_escaped_card_iban_and_id_fail_their_check() -> None:
    """If one ever slips out, the payment fails instead of reaching a stranger."""
    standins = fresh()

    cards = [standins.hide(f"41111111111111{i}", "card") for i in range(10, 60)]
    ibans = [
        standins.hide(f"DE893704004405320130{i}", "account") for i in range(10, 60)
    ]
    ids = [standins.hide(f"{i}345678Z", "government_id") for i in range(10, 60)]

    assert [card for card in cards if luhn(card)] == []
    assert [iban for iban in ibans if is_valid_iban(iban)] == []
    assert [
        value
        for value in ids
        for pattern, check in SHAPES.items()
        if check and pattern.fullmatch(value) and check(value)
    ] == []


def test_same_value_keeps_its_stand_in() -> None:
    """The model must see that both mean the same account."""
    standins = fresh()

    assert standins.hide("8820417736", "account") == standins.hide(
        "8820417736", "number"
    )


def test_surname_alone_shares_its_stand_in_with_the_full_name() -> None:
    """Then "email Zubiri" finds Niamh Zubiri's address, and two Niamhs stay two."""
    standins = fresh()

    full = standins.hide("Niamh Zubiri", "person").split()
    other = standins.hide("Niamh O'Brien", "person").split()

    assert standins.hide("Zubiri", "person") == full[1]
    assert full[0] == other[0] == "Niamh"
    assert full[1] != other[1]


def test_name_keeps_its_small_words_and_case() -> None:
    """de la gives nobody away, and all capitals stay all capitals."""
    standins = fresh()

    name = standins.hide("María de la Cruz", "person")

    assert name.split()[1:3] == ["de", "la"]
    assert standins.hide("CRUZ", "person") == name.split()[3].upper()


def test_title_and_possessive_stay_outside_the_name() -> None:
    """The model still reads "Dr." and "'s"."""
    standins = fresh()
    first = standins.hide("Niamh", "person")

    assert standins.hide("Dr. Niamh's", "person") == f"Dr. {first}'s"


def test_name_first_seen_in_capitals_is_later_known_in_its_own_spelling() -> None:
    """NIAMH McDONALD on a bill must not turn a letter into shouting."""
    standins = fresh()
    standins.hide("MCDONALD", "person")
    stand_in = standins.hide("McDonald", "person")
    standins.hide("MCDONALD", "person")

    assert standins.names[stand_in] == "McDonald"


def test_stand_in_is_nowhere_in_the_conversation() -> None:
    """Else restoring would change a real value."""
    made_up = [a + b for a in WORDS.last_starts for b in WORDS.last_ends]
    *taken, free = [name for name in made_up if len(name) > 6]

    assert fresh(text=" ".join(taken)).hide("Zubiri", "person") == free


def test_new_text_with_a_stand_in_in_it_retires_that_stand_in() -> None:
    """A later message happens to hold the same number."""
    standins = fresh()
    first = standins.hide("8820417736", "account")

    standins.avoid(f"another account: {first}")

    assert standins.hide("8820417736", "account") != first
    assert first not in standins.values


@pytest.mark.parametrize(
    ("value", "kind"),
    [("417", "secret"), ("339", "account")],
)
def test_short_values_get_a_code(value: str, kind: str) -> None:
    """A fake 417 could be a normal number in a reply."""
    assert fresh().hide(value, kind) == f"{kind.upper()}_1"


def test_long_contact_list_never_runs_out() -> None:
    """More people than there are names in the list."""
    standins = fresh()

    names = {standins.hide(f"Ana{i}x Lopez{i}x", "person") for i in range(500)}

    assert len(names) == 500


def test_restart_gives_the_same_stand_ins_in_any_order() -> None:
    """The model must not see a second name for one person halfway through a chat."""
    values = [
        ("Niamh Zubiri", "person"),
        ("8820417736", "account"),
        ("a@b.ie", "email"),
    ]
    before, after = fresh(), fresh()

    first = [before.hide(value, kind) for value, kind in values]
    second = [after.hide(value, kind) for value, kind in reversed(values)]

    assert second[::-1] == first


def test_other_chat_gives_other_stand_ins() -> None:
    """Else the provider could tell it's the same person."""
    other = StandIns(seed=b"chat 2")

    assert other.hide("8820417736", "account") != fresh().hide("8820417736", "account")
