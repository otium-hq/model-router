"""Made-up values that look like the real ones, and belong to nobody wherever such a range exists."""

import hmac
import random
import re
import string
from pathlib import Path
from typing import Final

import yaml
from pydantic import BaseModel

from src.redaction import checks
from src.redaction.first_names import NAME_WORD, TITLES, first_names
from src.redaction.phones import made_up_phone
from src.redaction.valid import is_iban, would_pass


class _Words(BaseModel):
    """What names and mailboxes are made of."""

    last_starts: list[str]
    last_ends: list[str]
    mailboxes: list[str]


WORDS: Final = _Words(
    **yaml.safe_load(Path(__file__).with_name("names.yml").read_text())
)
# Reason: without l, I, O, 0, 1, a model copies it right
SECRET_CHARS: Final = (
    "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # noqa: S105  # nosec B105
)
# Reason: a fake 417 could be a normal number in a reply, but a coded account can't fill a number field
MIN_LOOKALIKE: Final = 6
MIN_ACCOUNT: Final = 4
MAX_SECRET: Final = 40


class StandIns:
    """The stand-ins of one conversation, and the real values behind them."""

    def __init__(self, seed: bytes, text: str = "") -> None:
        """Start empty.

        Args:
            seed: Secret, one per chat. The same seed gives the same stand-ins, so nothing is stored
            text: What the conversation says so far; no stand-in may be in it

        """
        self.values: dict[str, str] = {}
        self.names: dict[str, str] = {}
        self.surnames: set[str] = set()  # never let through, wherever they stand
        self.kinds: set[str] = set()
        self.links: set[str] = set()  # sent to the model, stand-ins included
        self._seed = seed
        self._rng = random.Random()  # noqa: S311  # nosec B311: reseeded per value
        self._text = text.casefold()
        self._codes = 0

    def avoid(self, text: str) -> None:
        """Retire every stand-in that new text turns out to hold as a real value."""
        self._text = text.casefold()
        self.values = {k: v for k, v in self.values.items() if self._is_new(k)}
        self.names = {k: v for k, v in self.names.items() if self._is_new(k)}

    def hide(self, value: str, kind: str, coded: bool = False) -> str:
        """Return the stand-in for a value, always the same one in a conversation.

        Args:
            value: What to hide
            kind: What it is
            coded: Whether it becomes ACCOUNT_1, which nobody takes for a real number

        """
        self.kinds.add(kind)
        if kind == "family":
            return self._made_up(value)
        if kind == "person":
            return NAME_WORD.sub(self._name, value)
        for stand_in, real in self.values.items():
            if real == value:
                return stand_in
        self._reseed(value)
        stand_in = self._code(kind) if coded else self._draw(value, kind)
        self.values[stand_in] = value
        return stand_in

    def _reseed(self, value: str) -> None:
        """Reason: drawn from the value itself, a stand-in doesn't depend on what came before it."""
        self._rng.seed(hmac.digest(self._seed, value.casefold().encode(), "sha256"))

    def _is_new(self, stand_in: str) -> bool:
        return stand_in.casefold() not in self._text

    def _code(self, kind: str) -> str:
        self._codes += 1
        return f"{kind.upper()}_{self._codes}"

    def _draw(self, value: str, kind: str) -> str:
        size = checks.count_digits(value) + checks.count_letters(value)
        smallest = MIN_ACCOUNT if kind in ("account", "number") else MIN_LOOKALIKE
        if kind not in LOOKALIKES or size < smallest:
            return self._code(kind)
        while True:
            stand_in = self._lookalike(value, kind)
            if (
                self._is_new(stand_in)
                and stand_in not in self.values
                and not would_pass(stand_in, kind)
            ):
                return stand_in

    def _lookalike(self, value: str, kind: str) -> str:
        match kind:
            case "email":
                return f"{self._rng.choice(WORDS.mailboxes)}{self._rng.randint(100, 999)}@example.net"
            case "phone":
                return made_up_phone(value, self._rng)
            case "secret":
                size = min(len(value), MAX_SECRET)
                return "".join(self._rng.choices(SECRET_CHARS, k=size))
            case _:
                return self._same_shape(value, kind)

    def _same_shape(self, value: str, kind: str) -> str:
        """Another digit for each digit and letter for each letter."""
        start = 1 if kind == "card" else 2 if is_iban(value) else 0
        drawn = value[:start] + "".join(
            self._same_type(char, first=i == 0 and not start)
            for i, char in enumerate(value[start:])
        )
        # Reason: 9xx with a middle under 50 was never given out, as an SSN or a tax number
        return re.sub(
            r"^\d(\d\d-)\d(\d-\d{4})$",
            lambda ssn: f"9{ssn[1]}{self._rng.randint(0, 4)}{ssn[2]}",
            drawn,
        )

    def _same_type(self, char: str, first: bool) -> str:
        if char.isdigit():
            return str(self._rng.randint(1 if first else 0, 9))
        if char.isalpha():
            letters = (
                string.ascii_uppercase if char.isupper() else string.ascii_lowercase
            )
            return self._rng.choice(letters)
        return char

    def _name(self, word: re.Match[str]) -> str:
        """One made-up word per surname. "Niamh" stays in "Niamh Zubiri", but alone it only gets here if it's unclear."""
        real = word[0]
        # Reason: the "de" in "Ana de la Cruz" stays, but not all of "ana cruz"
        particle = word.start() > 0 and real.islower() and not word.string.islower()
        stays = (
            word[0] != word.string
            and real.casefold() not in self.surnames
            and word.start() in first_names(word.string)
        )
        if stays or particle or len(real) < 2 or real.lower() in TITLES:
            return real
        return self._made_up(real)

    def _made_up(self, real: str) -> str:
        known = next(
            (k for k, v in self.names.items() if v.casefold() == real.casefold()), None
        )
        self._reseed(real)
        stand_in = known or self._new_name()
        # Reason: McDonald tells how to spell it, MCDONALD and mcdonald don't
        if known is None or not (real.isupper() or real.islower()):
            self.names[stand_in] = real
        if real.isupper():
            return stand_in.upper()
        return stand_in.lower() if real.islower() else stand_in

    def _new_name(self) -> str:
        while True:
            made_up = self._rng.choice(WORDS.last_starts) + self._rng.choice(
                WORDS.last_ends
            )
            if len(self.names) > len(WORDS.last_starts) * len(WORDS.last_ends) // 4:
                made_up += self._rng.choice(WORDS.last_ends)
            # Reason: a long one is found inside "mhalloway" and in no normal word
            if len(made_up) > 6 and self._is_free(made_up):
                return made_up

    def _is_free(self, name: str) -> bool:
        return name not in self.names and self._is_new(name)


LOOKALIKES: Final = frozenset(
    {"email", "phone", "card", "account", "number", "government_id", "secret"}
)
