import pytest

from src.redaction.rules import find

PHRASE = "legal winner thank year wave sausage worth useful legal winner thank yellow"


def covers(text: str, value: str) -> bool:
    """One found span holds the whole value."""
    start = text.index(value)
    return any(
        span.start <= start and span.end >= start + len(value) for span in find(text)
    )


@pytest.mark.parametrize(
    "text",
    [
        f"my backup is {PHRASE} ok?",
        PHRASE.title(),
        PHRASE.replace(" ", ", "),
        PHRASE.replace(" ", "\n"),
        "\n".join(f"{i}. {word}" for i, word in enumerate(PHRASE.split(), 1)),
        "Restore it from " + "abandon " * 23 + "art",
    ],
)
def test_seed_phrase_without_a_label_is_hidden(text: str) -> None:
    """Whoever reads it owns the wallet."""
    low = text.lower()
    words = PHRASE.split() if "sausage" in low else ["abandon", "art"]
    start, end = low.index(words[0]), low.rindex(words[-1]) + len(words[-1])

    assert any(span.start <= start and span.end >= end for span in find(text))


@pytest.mark.parametrize(
    "text",
    [
        "seed phrase: copper lunar biscuit orbit velvet anchor mimic tunnel fossil ginger wisdom raven",
        "Recovery phrase is legal winner thank year wave sausage worth useful legal winner thank yelow",
    ],
)
def test_mistyped_or_foreign_phrase_is_hidden_after_its_label(text: str) -> None:
    """One wrong letter, and it's still the wallet."""
    assert covers(text, text.split()[-1])


@pytest.mark.parametrize(
    "text",
    [
        "legal winner thank year wave sausage worth useful legal winner thank year",
        "You can save the seed phrase on paper, and never type it into a website or send it to anybody at all.",
        "at 12:30:45:10 and 2001:db8::1, build a483.e72",
        "abi 0x5aAeb6053F3E94C9, topic 0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
        "the 2fa secret is in AUTHENTICATOR",
        "id 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNb",
    ],
)
def test_text_that_only_looks_like_one_stays(text: str) -> None:
    """Checksums and lengths keep false alarms rare."""
    assert [text[span.start : span.end] for span in find(text)] == []
