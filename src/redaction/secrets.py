"""Keys, tokens, passwords and short codes. Key patterns come from gitleaks, see gitleaks.toml."""

import math
import re
import tomllib
from collections import Counter
from pathlib import Path
from typing import Final

from pydantic import BaseModel, ConfigDict, Field

from src.redaction.near import find_near, near
from src.redaction.text import Span


class KeyRule(BaseModel):
    """One gitleaks rule: tried only if a keyword is in the text."""

    model_config = ConfigDict(frozen=True)

    id: str
    regex: re.Pattern[str]
    entropy: float = 0
    group: int = Field(default=0, alias="secretGroup")
    keywords: list[str] = []


KEY_RULES: Final = [
    KeyRule(**rule)
    for rule in tomllib.loads(
        (Path(__file__).parent / "gitleaks.toml").read_text(encoding="utf-8")
    )["rules"]
]
# Reason: gitleaks wants the exact length; a cut or mistyped key is still private
PREFIXED: Final = re.compile(
    r"(?<![A-Za-z0-9])(?:gh[pousr]_|github_pat_|gl[a-z]{2,5}-|xox[a-z]-|sk-|[prs]k_(?:live|test|prod)_|npm_|hf_|pypi-|AIza|SG\.|dop_v1_|shp[a-z]{2}_"
    r"|AGE-SECRET-KEY-)(?=[\w.-]{0,99}\d)[\w.-]{10,}|(?<![A-Za-z0-9])A[KS]IA[A-Z0-9]{12,}|(?<![A-Za-z0-9])ey[\w-]{8,}\.ey[\w-]+(?:\.[\w-]*)?"
)
PRIVATE_KEY: Final = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.+?(?:-----END [A-Z ]*-----|\Z)",
    re.DOTALL,
)
URL_PASSWORD: Final = re.compile(
    r"(?<=://)[^\s:/@]{1,99}:(?P<value>[^\s@]{1,200})(?=@)"
)
KEY_NAMES: Final = (
    r"(?:secret[ _-]?)?access[ _-]?key(?:[ _-]?id)?|(?:secret|application)[ _-]?key|key[ _-]?id"
)
# Reason: a password may start with any other symbol
PASSWORD: Final = near(
    # Reason: long names first, or "secret" takes "access" as its value
    rf"{KEY_NAMES}|pass(?:word|wd|phrase|code)?|pwd|passwort|kennwort|contrase[nñ]a|mot[ _]de[ _]passe|senha|secret|token"
    r"|api[ _-]?key|private[ _-]?key",
    r"""(?<=")[^"\n]{4,200}(?=")|(?<=')[^'\n]{4,200}(?=')|[^\s"'<>|]{4,200}+""",
    punctuation=r"""[ \t:=>"'*|(.;_,-]""",
)
# Reason: "--password PASSWORD" in instructions names the spot, it isn't one
PLACEHOLDER: Final = re.compile(
    r"(?:(?:YOUR|MY)[_-])?(?:PASSWORD|PASSWD|PASSPHRASE|SECRET|TOKEN|API[_-]?KEY)[`\"'.,;:!?)]*"
)
BEARER: Final = r"[\w.~+/=-]{8,2000}+"
AUTHORIZATION: Final = re.compile(
    rf"""(?i)(?<![a-z])authorization["']{{0,2}} ?[:=] ?["']?(?:(?:bearer|basic|token|apikey) )?(?P<value>{BEARER})"""
)
# Reason: without the header's colon, a digit or real length tells a token from "bearer certificates"
KEY_NEAR: Final = near(
    rf"authorization|bearer(?:[ _-]?token)?|{KEY_NAMES}",
    rf"(?=[^\s\"']{{0,200}}\d|[\w.~+/=-]{{20}}){BEARER}",
)
CARD_CODE: Final = near(
    r"cvv2?|cvc2?|csc|cvn2?|cid|cav2?|security[ _]?code|card[ _]?code",
    r"\d{3,4}(?![A-Z0-9])",
)
ONE_TIME: Final = near(
    r"otp|one-?time[ _]?(?:code|password|pin)|passcode|pin|code",
    r"(?:[A-Z]{1,3}-)?(?:\d{2,4}(?:[ .-]{1,3}\d{2,4}){1,3}|\d{4,8})(?![\d.]\d|\d)",
)
PUBLIC_CODES: Final = re.compile(
    r"(?i)(?<![a-z])(?:error|exit|status|response|return|http|country|area|zip|post(?:al)?|billing|diagnosis|procedure|denial|dress|source|qr|promo|icd)[ _-]?$"
)


def _entropy(value: str) -> float:
    return -sum(
        n / len(value) * math.log2(n / len(value)) for n in Counter(value).values()
    )


def keys(text: str) -> list[Span]:
    """API keys, tokens and private keys."""
    lowered = text.lower()
    spans = [
        Span(start=found.start(), end=found.end(), kind="secret")
        for pattern in (PREFIXED, PRIVATE_KEY)
        for found in pattern.finditer(text)
    ]
    for rule in KEY_RULES:
        if not any(keyword in lowered for keyword in rule.keywords):
            continue
        for found in rule.regex.finditer(text):
            group = rule.group or next(
                (i for i, value in enumerate(found.groups(), 1) if value), 0
            )
            if _entropy(found[group]) >= rule.entropy:
                start, end = found.span(group)
                spans.append(Span(start=start, end=end, kind="secret"))
    return spans


def _is_alone(found: re.Match[str]) -> bool:
    """A label that ends its line, and a value with the next line to itself."""
    rest = found.string[found.end("value") :][:1]
    gap = found.string[found.start("gap") : found.end("gap")].strip(" \t")
    return gap == "\n" and rest in ("", "\n", "\r")


def _is_password(found: re.Match[str]) -> bool:
    """Tell a password from prose: "password is required" isn't one, "tests pass, 3 skipped" neither."""
    if PLACEHOLDER.fullmatch(found["value"]):
        return False
    # Reason: only the new password's own match says it's one, the old one just follows it
    if "label" not in found.groupdict():
        return True
    gap = found.groupdict().get("gap") or ""
    explicit = ":" in gap or "=" in gap
    # Reason: token_pipe.py, token.refresh() and password-reset are code names
    code_name = "gap" in found.groupdict() and not gap.strip("_.-")
    # Reason: "tests pass, 3 skipped" is prose, "name": "password", "value": isn't
    listing = "," in gap and '"' not in gap and "'" not in gap
    elsewhere = "\n" in gap and not _is_alone(found)
    word = found["value"].rstrip(".,:;!?)").isalpha()
    prose = elsewhere or listing or code_name or word
    return explicit or not prose


def _password_end(text: str, found: re.Match[str]) -> int:
    """In a URL the password stops at the next &."""
    in_url = text[max(0, found.start() - 1) : found.start()] in ("?", "&")
    start, end = found.span("value")
    stop = text.find("&", start, end) if in_url else -1
    return end if stop < 0 else stop


def passwords(text: str) -> list[Span]:
    """A password near its name, or inside a URL."""
    return (
        [
            Span(start=found.start("value"), end=found.end("value"), kind="secret")
            for pattern in (URL_PASSWORD, AUTHORIZATION)
            for found in pattern.finditer(text)
        ]
        + [
            Span(
                start=found.start("value"),
                end=_password_end(text, found),
                kind="secret",
            )
            for found in find_near(text, PASSWORD)
            if _is_password(found)
        ]
        + [
            Span(start=found.start("value"), end=found.end("value"), kind="secret")
            for found in find_near(text, KEY_NEAR)
        ]
    )


def _is_public(text: str, found: re.Match[str]) -> bool:
    """Error codes, zip codes and the like stay."""
    if "label" not in found.groupdict():
        return False
    start = found.start("label")
    return PUBLIC_CODES.search(text[max(0, start - 14) : start]) is not None


def codes(text: str) -> list[Span]:
    """Card security codes and one-time codes, near their name."""
    return [
        Span(start=found.start("value"), end=found.end("value"), kind="secret")
        for pattern in (CARD_CODE, ONE_TIME)
        for found in find_near(text, pattern)
        if not _is_public(text, found)
    ]
