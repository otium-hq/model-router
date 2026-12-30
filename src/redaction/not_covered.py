"""What the model may see: codes for one sign-in or one parcel, birth dates, and the language to speak."""

import re
from typing import Final

from src.redaction.checks import count_digits
from src.redaction.codes import DIGITS
from src.redaction.contact import birth_dates
from src.redaction.text import Span, flatten

NAME: Final = (
    r"(?<![\w-])(?:otp|(?:one[ -]?time|single[ -]use) (?:[a-z-]{3,12} )?(?:(?:pass)?code|password|pin)|(?:verification|log-?in|sign-?in|2fa|sms|pick-?up|collection|delivery) code"
    r"|einmal(?:code|passwort|pin)|(?:bestätigungs|abhol)code|c[oó]digo de (?:verificaci[oó]n|un solo uso)|code de v[ée]rification)(?![\w-])"
)
# Reason: "code for the account 8837" has other numbers after it, so few words may stand between
IS: Final = (
    r"(?: (?:for|to) (?:[a-z'-]{1,20} ){1,6}?(?:is|was))?[ \"']{0,2}(?: ?[:=-]| is| was| lautet| ist| es| est)?[ :\n\"']{1,4}"
)
SOON: Final = (
    r"(?:expires?|valid|good|gültig|läuft|caduca|expire)[^\d\n]{1,20}\d{1,2} ?(?:min|sec|sek|hour|stunde)"
)
CODE: Final = rf"(?P<value>{DIGITS})"
PATTERNS: Final = tuple(
    re.compile(rf"(?i){pattern}")
    for pattern in (
        rf"{NAME}{IS}{CODE}",
        rf"{CODE} (?:is|ist|es|est) (?:your|the|my|dein|ihr|tu|su|votre) (?:[\w-]{{1,20}} ){{0,2}}?{NAME}",
        rf"(?<![\w-])code(?: is|:)? {CODE}[.,;]? ?\(?(?:it |and |this code )?(?:is )?{SOON}",
        rf"(?<![\w-])(?:use|enter|type) (?:the )?code {CODE} to (?:sign|log|verify|confirm)",
    )
)
# Codes that last. One of these words in the line, and every code in it stays hidden
LASTING: Final = re.compile(
    r"(?i)(?<![a-z])(?:cards?|visa|mastercard|amex|cv[vcn]2?|back|backup|recovery|reset|reusable|permanent|door|gate|garage|alarm|safe|vault|lock|keypad|building|lobby|house|sim|puk"
    r"|(?<!time )(?<!use )pins?|karte|tür|tarjeta|puerta|carte|porte)(?![a-z])"
)

# Reason: the name model takes "Language: Spanish" for a place now and then
LANGUAGES: Final = frozenset({"english", "spanish", "inglés", "español", "castellano"})


def _one_time(flat: str, spans: list[Span]) -> list[Span]:
    """What the text clearly calls a one-time code. If it's anything else as well, it isn't here."""
    one_time = {
        found.span("value")
        for pattern in PATTERNS
        for found in pattern.finditer(flat)
        if 4 <= count_digits(found["value"]) <= 8
        and not LASTING.search(_line(flat, *found.span()))
    }
    return [
        span
        for span in spans
        if (span.start, span.end) in one_time and span.kind in ("secret", "number")
    ]


def _in_birth_dates(flat: str, spans: list[Span]) -> list[Span]:
    """Reason: "born 14 03 1959" looks like a number, and made-up digits there give a wrong age."""
    return [
        span
        for date in birth_dates(flat)
        for span in spans
        if (date.start <= span.start and span.end <= date.end)
        or (
            span.start < date.end
            and span.end > date.start
            and span.kind in ("secret", "number", "account", "phone")
            and not count_digits(
                flat[span.start : date.start] + flat[date.end : span.end]
            )
        )
    ]


def without_not_covered(text: str, spans: list[Span]) -> list[Span]:
    """Leave out what may reach the model."""
    flat = flatten(text)
    let_out = _one_time(flat, spans) + _in_birth_dates(flat, spans)
    return [
        span
        for span in spans
        if span not in let_out
        and (
            span.kind == "family"
            or text[span.start : span.end].strip().lower() not in LANGUAGES
        )
    ]


def _line(text: str, start: int, end: int) -> str:
    stop = text.find("\n", end)
    return text[text.rfind("\n", 0, start) + 1 : stop if stop >= 0 else len(text)]
