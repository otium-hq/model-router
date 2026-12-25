"""What opens a wallet or an account for good: seed phrases, one-time-code seeds, addresses, tokens.

seed_words.txt is BIP-39's English list, MIT licensed: github.com/bitcoin/bips/blob/master/bip-0039.mediawiki
"""

import hashlib
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Final

from src.redaction.near import find_near, near
from src.redaction.text import Span

SEED_WORDS: Final = {
    word: number
    for number, word in enumerate(
        Path(__file__).with_name("seed_words.txt").read_text().split()
    )
}
SEED_SIZES: Final = (24, 21, 18, 15, 12)
SEED_WORD: Final = re.compile(r"[a-z]{3,8}")
# twelve or more short words in a row, maybe numbered: "1. legal 2. winner"
WORD_RUN: Final = re.compile(
    r"(?i)(?<!\w)[a-z]{3,8}(?!\w)(?:[\s,;]{1,4}(?:\d{1,2}[.):]?\s{0,3})?[a-z]{3,8}(?!\w)){11,}+"
)
SEED_LABEL: Final = re.compile(
    r"(?i)(?:(?:seed|recovery|backup|secret)[ _-]?(?:phrase|words)|mnemonic)(?P<gap>\W{1,6}(?:is\W{1,3})?)(?:1[.):]\s?)?$"
)
OTPAUTH: Final = re.compile(r"(?i)otpauth(?:-migration)?://[^\s\"'<>]+")
ONE_TIME_SEED: Final = near(
    r"totp|2fa|mfa|otp|authenticator|(?:setup|secret)[ _-]?key|secret",
    r"(?-i:[A-Z2-7]{16,128}|[A-Z2-7]{4}(?:[ -]{1,3}[A-Z2-7]{4}){3,31}|[a-z2-7]{4}(?: {1,3}[a-z2-7]{4}){3,31})(?![\w=])",
)
TOKEN: Final = re.compile(
    r"(?<![A-Za-z0-9])(?:hf|dckr_pat|dckr_oat|glsa|glc)_[\w=-]{16,400}"
)
BASE58: Final = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
COIN_ADDRESS: Final = re.compile(
    rf"(?<!\w)(?:[13][{BASE58}]{{25,34}}|T[{BASE58}]{{33}})(?!\w)"
)
SHAPED_ADDRESS: Final = re.compile(
    r"(?<!\w)(?:(?i:bc1[02-9ac-hj-np-z]{11,71})|0[xX][0-9a-fA-F]{40})(?!\w)"
)
COIN_NEAR: Final = near(
    r"bitcoin|btc|tron|trx|wallet(?:[ _]address)?",
    rf"(?-i:(?:[13][{BASE58}]{{25,34}}|T[{BASE58}]{{32,34}})(?!\w))",
)
MAC: Final = re.compile(
    r"(?i)(?<![\w:.-])(?!(?:00|ff)([:-])(?:(?:00|ff)\1){4}(?:00|ff))"
    r"(?:[0-9a-f]{2}([:-])(?:[0-9a-f]{2}\2){4}[0-9a-f]{2}|[0-9a-f]{4}\.[0-9a-f]{4}\.[0-9a-f]{4})(?![\w:-]|\.\w)"
)


def _is_seed(words: list[str]) -> bool:
    """BIP-39 hides a checksum in the last word: one random phrase in sixteen passes, or fewer."""
    bits = "".join(f"{SEED_WORDS[word]:011b}" for word in words)
    size = len(bits) * 32 // 33
    entropy = int(bits[:size], 2).to_bytes(size // 8)
    check = f"{hashlib.sha256(entropy).digest()[0]:08b}"
    return bits[size:] == check[: len(bits) - size]


def seed_phrases(text: str) -> list[Span]:
    """Twelve to 24 words that open a wallet."""
    spans: list[Span] = []
    for run in WORD_RUN.finditer(text):
        found = list(SEED_WORD.finditer(text.lower(), *run.span()))
        words = [word[0] for word in found]
        label = SEED_LABEL.search(text, max(0, run.start() - 40), run.start())
        listed = sum(word in SEED_WORDS for word in words[:12])
        if label and (":" in label["gap"] or listed >= 9):
            # Reason: after its label, a mistyped phrase counts too
            last = found[: SEED_SIZES[0]][-1]
            spans.append(Span(start=run.start(), end=last.end(), kind="secret"))
        spans += [
            Span(start=found[i].start(), end=found[i + size - 1].end(), kind="secret")
            for i in range(len(words) - 11)
            for size in SEED_SIZES
            if i + size <= len(words)
            and all(word in SEED_WORDS for word in words[i : i + size])
            and _is_seed(words[i : i + size])
        ]
    return spans


def _is_coin(address: str) -> bool:
    """Bitcoin and Tron end in four check bytes."""
    number = 0
    for char in address:
        number = number * 58 + BASE58.index(char)
    if number >= 1 << 200:
        return False
    raw = number.to_bytes(25)
    again = hashlib.sha256(hashlib.sha256(raw[:-4]).digest()).digest()
    return again[:4] == raw[-4:]


def _wallets(text: str) -> Iterator[re.Match[str]]:
    yield from SHAPED_ADDRESS.finditer(text)
    yield from (found for found in COIN_ADDRESS.finditer(text) if _is_coin(found[0]))


def wallets(text: str) -> list[Span]:
    """Seeds, addresses and tokens with a fixed shape, and MAC addresses."""
    return [
        *seed_phrases(text),
        *(
            Span(start=found.start(), end=found.end(), kind=kind)
            for kind, matches in (
                ("secret", OTPAUTH.finditer(text)),
                ("secret", TOKEN.finditer(text)),
                ("account", _wallets(text)),
                ("number", MAC.finditer(text)),
            )
            for found in matches
        ),
        *(
            Span(start=found.start("value"), end=found.end("value"), kind=kind)
            for kind, pattern in (("secret", ONE_TIME_SEED), ("account", COIN_NEAR))
            for found in find_near(text, pattern)
        ),
    ]
