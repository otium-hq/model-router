"""PINs, door codes, one-time codes and card codes, the way people write them to each other."""

import re
from typing import Final

from src.redaction.reach import with_more
from src.redaction.text import Span

PLACE: Final = (
    r"(?:(?:front|back|side|garden|car)[ -])?(?:door|gate|garage|alarm|entry|entrance|lock|building|key ?pad|safe|shed|lift|elevator|lobby|locker|house|flat|vault|padlock|bike lock|garden|barn)"
)
SHORT_CODE: Final = (
    r"cvv2?|cvc2?|csc|cvn|security code|card code|digits on the back|\d[ -]digit (?:security )?code|code on the back"
)
CODE: Final = (
    r"(?<![a-z])(?:otp|one[ -]?time (?:[a-z-]{3,12} )?(?:pass)?(?:code|word)|(?:verification|log-?in|sign-?in|access|confirmation|activation|unlock)[ -]code"
    rf"|pin(?: code| number)?|passcode|{PLACE}[ -]?code|code (?:for|to|on|at|of) (?:[a-z']{{1,10}} ){{0,3}}{PLACE}|\w{{0,12}}(?:einmal|tür|tor|zugangs|sicherheits)code|digicode|c[oó]digo de (?:la |el )?(?:puerta|entrada|acceso|seguridad)|code (?:de |d')(?:la |l')?(?:porte|entr[ée]e|acc[eè]s)|code to (?:disarm|unlock|open|enter|get in|log ?in|sign ?in|start|activate)|code by (?:text|sms|e?mail|phone)|combination(?! of)|combo|2fa(?: code)?|authenticator|(?:backup|recovery|pick-?up|reset|temporary|entry|guard|security|sms|text(?:ed)?) code|puk|{SHORT_CODE})(?![a-z])"
)
DIGITS: Final = (
    r"(?<![\w.,/-])(?!\d+\.\d\d(?!\d|\.\d))(?:[A-Z]{1,3}-)?(?:\d{2,4}[ .-]\d{2,4}(?:[ .-]\d{2,4})?|\d{4,8})(?![\d.]\d|\w)"
)
SHORT_DIGITS: Final = r"(?<![\w.,/-])\d{3,4}(?![\d.]\d|\w)"
TO_DIGITS: Final = (
    r"(?: ?\(\d[ -]digits?\))?(?:(?!\. )[^\d\n]){0,70}?(?:\?\s{0,3}[^\d\n]{0,40}?)?"
)
CODES: Final = tuple(
    re.compile(rf"(?i){pattern}")
    for name, digits in ((CODE, DIGITS), (rf"(?<![a-z])(?:{SHORT_CODE})(?![a-z])", SHORT_DIGITS))
    for pattern in (
        rf"{name}{TO_DIGITS}(?P<value>{digits})",
        rf"(?P<value>{digits})(?:,? (?:is|was|as|for|ist|es|that's)| ?[-(=]) ?(?:[a-z'-]{{1,20}} ){{0,5}}?{name}",
    )
)  # fmt: skip
# The place or what it's for instead of the word "code"
KEYPADS: Final = tuple(
    re.compile(rf"(?i){pattern}")
    for pattern in (
        rf"(?<![a-z]){PLACE}(?: ?[:=]|[^\d\n.?!]{{0,40}}? (?:takes|opens with|unlocks with|wants|needs|is now|press|dial)) ?(?P<value>{DIGITS})",
        rf"(?<![a-z])(?:alarm|key ?pad|safe|vault|(?:pad|bike )?lock)[^\d\n.?!]{{0,20}} is (?P<value>{DIGITS})",
        r"(?<![a-z])(?:(?:suitcase|bike|pad|locker|luggage) ?lock|back of (?:the )?card)(?: is|:)? (?P<value>\d{3,4})(?![\w.])",
        rf"(?P<value>{DIGITS}) (?:opens|unlocks|disarms) (?:the |my |our )?(?:[a-z]{{1,12}} )?{PLACE}",
        rf"(?<![a-z])(?:unlocks?|opens?) (?:with|using) (?P<value>{DIGITS})",
        rf"(?<![a-z])(?:enter|use|type|punch in|key in|dial|text|reply with|gib|introduce|saisissez) (?:the code )?(?P<value>{DIGITS})"
        r" (?:to|at|on|in|when|for|zum|para|pour) [^\n.]{0,30}?(?:verify|confirm|log|sign|unlock|open|continue|finish|approve|door|gate|keypad|account|activate|bestätigen|confirmar|confirmer)",
    )
)
MORE_CODES: Final = re.compile(
    rf"(?i),? ?(?:and |but )?(?:on|for|in|at|the)(?!\w)[^\d\n.?!]{{1,40}}?(?P<value>{SHORT_DIGITS}|{DIGITS})"
)


def far_codes(text: str) -> list[Span]:
    """PINs, door codes, one-time codes and card codes, before or after their name."""
    return [
        Span(start=found.start("value"), end=found.end("value"), kind="secret")
        for pattern in (*CODES, *KEYPADS)
        for found in with_more(text, pattern, MORE_CODES)
    ]
