"""Email addresses, phone numbers and birth dates."""

import re
from typing import Final

from src.redaction.near import find_near, near
from src.redaction.text import CAMEL_START, Span

# Reason: every repeat is capped, or a long run of letters takes minutes
EMAIL: Final = re.compile(
    r"(?i)[\w+][\w.+'-]{0,63}(?:@|%40)[a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63}){0,8}\.[a-z][a-z0-9-]{1,62}"
)
PHONES: Final = tuple(
    re.compile(pattern)
    for pattern in (
        r"(?<![\w.])\+\d{1,3}(?:[ .()/-]{0,5}\d){6,13}(?!\w)",
        r"(?<![\w.])00\d{1,3}(?:[ .()/-]{0,5}\d){6,13}(?!\w)",
        r"(?<![\w.])(?:1[ .-])?\([2-9]\d{2}\)[ .-]{0,3}\d{3}[ .-]{0,3}\d{4}(?!\w)",
        r"(?<![\w.])(?:0 {0,3})?\(0?\d{1,4}\)(?:[ .-]{0,3}\d){6,9}(?!\w)",
    )
)
MONTHS: Final = (
    r"""(?:jan|feb|m[aä]+r|apr|ma[ijy]|jun|jul|aug|sep|o[ckt]t|nov|de[czs]|ene|abr|ago|dic|f[eé]v|avr|mai
|juin|juil|ao[uû]t|d[eé]c|gen|mag|giu|lug|set|out|mrt|mei)[a-zéûçäö]*\.?""".replace(
        "\n", ""
    )
)
YEAR: Final = r"(?:(?:19|20)\d{2}|'?\d{2})"
ORDINAL: Final = (
    r"(?:(?:twenty|thirty)[ -])?(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth)"
    r"|(?:ten|eleven|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)th|twelfth|twentieth|thirtieth"
)
SPOKEN_YEAR: Final = (
    rf"(?:{YEAR}|(?:nineteen|twenty|two thousand)(?:[ -](?:and |oh[ -])?[a-z]{{3,9}}){{1,2}})"
)
DATE: Final = "|".join(
    (
        r"(?:19|20)\d{2}[-/. ]\d{1,2}[-/. ]\d{1,2}",
        r"(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])",
        r"(?:(?:0[1-9]|[12]\d|3[01])(?:0[1-9]|1[0-2])|(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01]))(?:19|20)\d{2}",
        rf"\d{{1,2}}[-/. ]{{1,2}}\d{{1,2}}[-/. ]{{1,2}}{YEAR}",
        rf"\d{{1,2}}(?:st|nd|rd|th|er|[ºo.])?[\s-]*(?:de |of )?{MONTHS}[\s,-]*(?:de |del )?{YEAR}",
        rf"{MONTHS}\s*\d{{1,2}}(?:st|nd|rd|th)?,?\s*{YEAR}",
        rf"(?:{ORDINAL}) (?:of )?{MONTHS},? {SPOKEN_YEAR}",
        rf"{MONTHS} (?:the )?(?:{ORDINAL}|\d{{1,2}}(?:st|nd|rd|th)?),? {SPOKEN_YEAR}",
        rf"\d{{1,2}}(?:st|nd|rd|th)? (?:of )?{MONTHS},? {SPOKEN_YEAR}",
    )
)
BORN: Final = (
    r"""(?:born|birth[\s_-]?(?:day|date)?|b-?day|d\.?\s?o\.?\s?b\b\.?|nacid[oa]|naci[oó]|nacimiento|cumplea[nñ]os
|n[eé]e?(?=[ _]le)|naissance|anniversaire|geb(?:oren|urts\w*|oorte\w*)?\b\.?|nat[oa](?=[ _]il)|nascita|nascid[oa]
|nascimento|f[oø]dt|f[oø]dselsdato|urodz\w*)""".replace(
        "\n", ""
    )
)
BIRTH_DATES: Final = (
    re.compile(
        rf"(?i){CAMEL_START}{BORN}[^\d\n]{{0,60}}?(?:\?\s{{0,3}}[^\d\n]{{0,40}}?)?(?<![\w])(?P<date>{DATE})(?!\d|T\d)"
    ),
    re.compile(rf"(?i)(?<![\d-])(?P<date>{DATE})[^\d\n.]{{1,40}}?{CAMEL_START}{BORN}"),
)

OTHER_NUMBER: Final = re.compile(
    r"(?i)(?<![a-z])(?:\w{0,12}codes?|pins?|passcode|password|passwort|account|konto|cuenta|card|phone|tel|policy|member|licen[cs]e|passport|(?:number|no|nr|id)(?! (?:is|was)? ?born))(?![a-z])"
)
BIRTH_NEAR: Final = near(BORN, rf"(?:{DATE})(?!\d|T\d)")


def contacts(text: str) -> list[Span]:
    """Emails and phone numbers. Phones without a + or brackets are left to the net."""
    return [
        Span(start=found.start(), end=found.end(), kind=kind)
        for kind, patterns in (("email", (EMAIL,)), ("phone", PHONES))
        for pattern in patterns
        for found in pattern.finditer(text)
    ]


# A calendar's CN=, and a Japanese name before "san" and the like
PEOPLE: Final = (
    re.compile(
        r"(?<![A-Za-z])CN=\"?(?P<value>[^\W\d][^;:,=@\"\n./]{1,60})(?=[;:,\"\n]|$)"
    ),
    re.compile(
        r"(?P<value>(?!皆|客|奥|神|患者|担当者|王|姫|仏)[一-龯々ァ-ヶー]{1,8})(?=さん|様|くん|ちゃん|先生|氏)"
    ),
)


def people(text: str) -> list[Span]:
    """Names in the few places where a format gives them away."""
    return [
        Span(start=found.start("value"), end=found.end("value"), kind="person")
        for pattern in PEOPLE
        for found in pattern.finditer(text)
    ]


def birth_dates(text: str) -> list[Span]:
    """A full date near a birth word, unless something in between says it's a code or a number."""
    return [
        Span(start=found.start(group), end=found.end(group), kind="birth_date")
        for matches, group in (
            *((pattern.finditer(text), "date") for pattern in BIRTH_DATES),
            (find_near(text, BIRTH_NEAR), "value"),
        )
        for found in matches
        if not OTHER_NUMBER.search(found[0])
    ]
