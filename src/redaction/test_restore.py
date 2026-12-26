import json

import pytest

from src.redaction.conceal import Body, conceal
from src.redaction.restore import (
    UnrestorableError,
    restore_call,
    StreamRestorer,
    restore_text,
)
from src.redaction.shell import UnsafeSpotError
from src.redaction.standins import StandIns
from src.redaction.test_conceal import people


@pytest.fixture
def standins() -> StandIns:
    """A conversation with one of each."""
    made = StandIns(seed=b"chat 1")
    made.values = {
        "2914177763": "8820417736",
        "kestrel129@example.net": "niamh@home.example",
        "+1 436 555 0153": "+353 85 123 4567",
        "4291 4177 7631 7066": "4111 1111 1111 1111",
        "DE60 5774 1487 7522 5023 91": "DE89 3704 0044 0532 0130 00",
        "SECRET_1": "837",  # nosec B105
        "Vu7A37XNbJ9": "pa$s`w0rd!x",
        "_8Nsv981Q6t227gi!": "$orL4tx6x0ui7Bf9%",
        "ab12cd34!$%&ef567gh8": "qr98st76#*@!uv543wx2",
        "qux224:08CYOly2VAUr-_AJcJ-7YLbgTiZkr3": "sha256:47DEQpj8HBSa-_TImW-5JCeuQeRkm5",
    }
    made.names = {"Maren": "Niamh", "Halloway": "O'Brien"}
    return made


@pytest.mark.parametrize(
    ("reply", "restored"),
    [
        ("Paid 2914177763.", "Paid 8820417736."),
        ("Mail Kestrel129@example.net", "Mail niamh@home.example"),
        (
            "Call +14365550153 or +1 (436) 555-0153",
            "Call +353 85 123 4567 or +353 85 123 4567",
        ),
        ('to "436 555-0153"', 'to "85 123 4567"'),
        ("card 4291-4177-7631-7066", "card 4111 1111 1111 1111"),
        ("It's ab12cd34!$%&ef567gh8.", "It's qr98st76#*@!uv543wx2."),
        ("It's _8Nsv981Q6t227gi!", "It's $orL4tx6x0ui7Bf9%"),
        (
            '"revision":"qux224:08CYOly2VAUr-_AJcJ-7YLbgTiZkr3"',
            '"revision":"sha256:47DEQpj8HBSa-_TImW-5JCeuQeRkm5"',
        ),
        ("card 4291417776317066", "card 4111 1111 1111 1111"),
        ("to DE60577414877522502391", "to DE89 3704 0044 0532 0130 00"),
        ("to de60-5774-1487-7522-5023-91", "to DE89 3704 0044 0532 0130 00"),
        ("your card ending in 7066", "your card ending in 1111"),
        ("account ****7763, 7763 km", "account ****7736, 7763 km"),
        ("Hi Maren Halloway, MAREN!", "Hi Niamh O'Brien, NIAMH!"),
        ("Das ist Marens Rad, Maren's bike", "Das ist Niamhs Rad, Niamh's bike"),
        ("maren-halloway.txt, maren_notes.md", "niamh-o'brien.txt, niamh_notes.md"),
        ("the code is SECRET_1", "the code is 837"),
        ("the code is Secret 1 or secret\\_1", "the code is 837 or 837"),
    ],
)
def test_reply_gets_the_real_values(
    standins: StandIns, reply: str, restored: str
) -> None:
    """Also when the model bends the spelling a little."""
    assert restore_text(reply, standins) == restored


@pytest.mark.parametrize(
    "reply",
    [
        "Mail maren.halloway@post.example",
        "See https://example.com/maren",
        "Dear MarenHalloway",
        "Mail mhalloway@post.example",
        "order 12914177763",
        "Ask PERSON_7",
        "Bin SECRET_12",
        "to DE60:5774:1487:7522:5023:91",
    ],
)
def test_leftover_stops_the_reply(standins: StandIns, reply: str) -> None:
    """A made-up name looks like a real person, so nothing may get through."""
    with pytest.raises(UnrestorableError):
        restore_text(reply, standins)


@pytest.mark.parametrize(
    ("said", "reply"),
    [
        ("https://news.ie/zubiri-wins", "It's (https://news.ie/{}-wins)."),
        ("{{url=https://news.ie/zubiri|date=2026}}", "https://news.ie/{}"),
        ("https://news.ie/zubiri", '<a href="https://news.ie/{}">here</a>'),
    ],
)
def test_a_link_from_the_conversation_can_be_used(said: str, reply: str) -> None:
    """Or an article about someone in the chat could never be opened."""
    # arrange
    standins = StandIns(seed=b"chat 1")
    chat: Body = {"messages": [{"role": "user", "content": f"Niamh Zubiri {said}"}]}
    conceal(chat, [people], standins)
    fake = next(k for k, v in standins.names.items() if v == "Zubiri").lower()
    # act
    actual = restore_text(reply.format(fake), standins)
    # assert
    assert actual == reply.format("zubiri")
    with pytest.raises(UnrestorableError):
        restore_text(f"https://other.ie/{fake}", standins)


def test_everyday_words_stay(standins: StandIns) -> None:
    """Restoring touches stand-ins only."""
    text = "She will march on 1 May; account 1, person 2, Marengo, 417 km."

    assert restore_text(text, standins) == text


def test_call_keeps_its_types(standins: StandIns) -> None:
    """A number field gets a number, text gets escaped, the rest stays."""
    arguments = '{"account": 2914177763, "note": "for Maren Halloway",  "due": 84.50}'

    assert (
        restore_call(arguments, standins)
        == '{"account": 8820417736, "note": "for Niamh O\'Brien",  "due": 84.50}'
    )


def test_command_is_quoted(standins: StandIns) -> None:
    """The shell must see one exact value."""
    arguments = json.dumps({"command": "msg send --to 'Maren Halloway'"})

    restored = json.loads(restore_call(arguments, standins))

    assert restored == {"command": "msg send --to 'Niamh O'\\''Brien'"}


def test_command_that_cannot_be_quoted_is_stopped(standins: StandIns) -> None:
    """Better no command than a wrong one."""
    arguments = json.dumps({"command": 'bash -c "login Vu7A37XNbJ9"'})

    with pytest.raises(UnsafeSpotError):
        restore_call(arguments, standins)


@pytest.mark.parametrize("size", [1, 2, 3, 5, 8, 13, 400])
def test_streamed_reply_comes_out_the_same(standins: StandIns, size: int) -> None:
    """However the provider cuts it up."""
    reply = (
        "Paid 2914177763 for Maren Halloway from card 4291 4177 7631 7066.\n\n"
        "Told kestrel129@example.net and +1 (436) 555-0153; code Secret 1, see https://example.com/a?b=1 for more. "
    ) * 2 + "Bye, Maren"
    chunks = [reply[start : start + size] for start in range(0, len(reply), size)]

    restorer = StreamRestorer(standins)
    actual = "".join(map(restorer.feed, chunks)) + restorer.finish()

    assert actual == restore_text(reply, standins)


def test_stream_does_not_wait_for_the_end(standins: StandIns) -> None:
    """The owner sees text while the model is still writing."""
    restorer = StreamRestorer(standins)

    early = "".join(restorer.feed("a few words ") for _ in range(60))

    assert early
    assert early + restorer.finish() == "a few words " * 60


def test_stream_stops_before_a_leftover_gets_out(standins: StandIns) -> None:
    """Text before it may already be out, the made-up address may not."""
    restorer = StreamRestorer(standins)
    out: list[str] = []
    reply = "Fine. " * 40 + "Mail maren.halloway@post.example now. " + "Fine. " * 40

    with pytest.raises(UnrestorableError):
        for char in reply:
            out.append(restorer.feed(char))  # noqa: PERF401

    assert "halloway" not in "".join(out)


def test_a_phone_in_brackets_comes_back_exactly() -> None:
    """A second bracket makes a wrong number in a contact."""
    standins = StandIns(seed=b"chat 1")
    stand_in = standins.hide("(503) 867-2291", "phone")

    actual = restore_text(f"call {stand_in} or ({stand_in[1:]}", standins)

    assert actual == "call (503) 867-2291 or (503) 867-2291"
