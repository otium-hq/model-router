"""Decides how sure the name model has to be, from how a word is written and what's before it."""

import re
from typing import Final

from src.redaction.checks import count_digits, count_letters
from src.redaction.contact import EMAIL

# How far "it's private" may fall behind "it's nothing". Higher hides more
LEANS: Final = {
    "person": 6.0,
    "address": 6.0,
    "email": 4.0,
    "phone": 4.0,
    "account": 6.0,
    "secret": 6.0,  # nosec B105: a label, not a password
}
# Reason: in file listings and API answers the model sees secrets everywhere
UNLABELLED: Final = 2.0
LABEL: Final = re.compile(
    r"(?i)(?<![\w-])(?:pass(?:word|wd|phrase|code)?|pwd|pin|secret|contrase[nñ]a|\w{0,12}(?:pass|kenn)wort|cv[vcn]2?|otp|log-?in|sign-?in"
    r"|(?:access|door|gate|alarm|security|booking|verification|confirmation|recovery|backup|gift)[ -]codes?|account|konto|cuenta|compte"
    r"|member(?:ship)?|policy|booking|confirmation|reference|licen[cs]e|plate|passport|serial)(?![\w-])"
)
# Links, paths and times
MACHINE: Final = re.compile(r"://|/\w|^\d{4}-\d\d-\d\dT")
TIMESTAMP: Final = re.compile(
    r"\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])T(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:[.,]\d{1,9})?)?(?:Z|[+-]\d\d:?\d\d)?"
)
LABEL_REACH: Final = 80
WRITTEN_AS_NAME: Final = 4.0
OTHER_WORD: Final = 1.0
# Reason: "Dr. Zubiri", "Niamh" and "O'Brien-Katz", but not "IBAN", "trip_planning" or "dishwasher"
NAME: Final = re.compile(r"(?:[^\W\d_a-z][^\W\d_]*[^\W\d_A-Z][.'\u2019-]?[ ,]{0,2})+")
# Reason: nobody shouts one word as a name, and "BEGIN:" or "Caller:" is a field
FIELD: Final = re.compile(r" ?:")
CUE: Final = re.compile(
    r"(?i)(?<![a-z])(?:cc:?|mister|miss|missus|doctor|doctora|dr|dra|mr|mrs|ms|frau|herr|se[nñ]or|se[nñ]ora|madame|monsieur"
    r"|mum|mom|dad|mother|father|sister|brother|son|daughter|wife|husband|(?:brother|sister|mother|father|son|daughter)[ -]in[ -]law"
    r"|aunt|auntie|uncle|cousin|niece|nephew|gran|granny|nana|grandma|grandpa|grandmother|grandfather|partner|girlfriend|boyfriend"
    r"|friend|neighbou?r|boss|colleague|coach|nurse|landlord|landlady"
    r"|mutter|vater|schwester|bruder|sohn|tochter|mann|tante|onkel|oma|opa|freund|freundin|nachbar|nachbarin|chef|chefin"
    r"|madre|padre|hermana|hermano|hija|hijo|esposa|esposo|marido|t[ií]a|t[ií]o|prima|primo|abuela|abuelo|amiga|amigo|jefa|jefe|vecina|vecino"
    r"|s[oœ]ur|fr[eè]re|fille|fils|oncle|cousine|mamie|papi|amie?|voisine?)[.,]? "
    r"(?P<name>[^\W\d_][\w'-]{1,30})"
)
# After such a word the model is shy: names score above this, "said" and "called" far below
AFTER_CUE: Final = 10.0
DAYS: Final = re.compile(
    r"(?i)(?:mon|tues|wednes|thurs|fri|satur|sun)day|today|tomorrow|yesterday"
)
NOT_PEOPLE: Final = frozenset(
    """amex|american express|visa|mastercard|maestro|discover|diners|diners club|jcb|unionpay|girocard|paypal|venmo|zelle|cash app
    |klarna|stripe|square|wise|revolut|monzo|n26|sparkasse|commerzbank|deutsche bank|santander|bbva|barclays|hsbc|lloyds|natwest
    |citi|citibank|wells fargo|bank of america|capital one|amazon|ebay|etsy|walmart|target|costco|kroger|tesco|aldi|lidl|ikea|rewe|edeka
    |carrefour|mercadona|starbucks|netflix|spotify|google|apple|github|gitlab|microsoft|openclaw|mercury|minerva|atlas|vulcan|fiscus|janus""".replace(
        "\n    ", ""
    ).split(
        "|"
    )
)
HEX: Final = (
    r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9a-f]{32}(?:[0-9a-f]{8}|[0-9a-f]{32}|[0-9a-f]{96})?"
)
# What no person has: IDs, hashes, addresses with a port, versions, sizes and times
MACHINE_SHAPES: Final = re.compile(
    rf"(?i)(?<![\w.])(?:(?:\d{{6}} )?(?:{HEX})|sha-?\d{{1,3}}|md5|(?:\d{{1,3}}\.){{3}}\d{{1,3}}(?::\d{{2,5}})?|[a-z][\w-]*(?:\.[\w-]+)*:\d{{2,5}}"
    r"|v?\d+(?:\.\d+){1,3}(?:[-+._]?[a-z]+[.\d]*)*|\d+ ?(?:ms|sec\w*|min\w*|hours?|bytes|[kmgt]i?b|rows?|lines|items|files|records|tokens|requests))(?![\w])"
)
SIZE: Final = re.compile(
    r"(?i) ?(?:ms|sec\w*|min\w*|hours?|bytes|[kmgt]i?b|rows?|lines|items|files|records|tokens|requests)(?!\w)"
)
# Reason: "You're OTIUM" would make "You're" a name, and hide it all over the instructions
CONTRACTION: Final = re.compile(
    r"(?i)\s*(?:i|you|he|she|it|we|they|that|there|here|who|what|where|let)['\u2019](?:m|re|s|ve|ll|d)(?!\w)"
)
AMOUNT: Final = r"\d{1,5}(?:[.,]\d+)*"
SUM: Final = rf" ?\(?(?<!\d){AMOUNT}(?: [-+\u2212\u2013\u00d7*/] {AMOUNT})+ = {AMOUNT}"
UNQUOTED: Final = re.compile(
    rf"{SUM}|(?P<value>(?:(?!{SUM})[^\"'`\u2018\u2019\u201a\u201c\u201d\u201e])+)"
)
PATH: Final = re.compile(r"(?<![\w/.~])(?:~|\.{1,2})?(?:/[\w.@+-]+)+/?")
# Reason: "/scans/Elm Road.pdf" goes on after the space, so only a path with a clear end counts
PATH_END: Final = re.compile(r"/$|\.[a-z]\w*$")
SECRET_LABEL: Final = re.compile(r"(?i)pass|pwd|key|secret|token|bearer|auth")
SECRET_REACH: Final = 40
MIN_ACCOUNT: Final = 6


def _is_machine(text: str, start: int, end: int) -> bool:
    """Whether nothing with a digit is left without the machine shapes. A hash after "key" may be one."""
    value = text[start:end]
    if re.search(rf"(?i){HEX}", value) and SECRET_LABEL.search(
        text[max(0, start - SECRET_REACH) : start]
    ):
        return False
    if value.strip().isdigit() and SIZE.match(text, end):
        return True
    # Reason: the model needs times for calendars and logs. Next to anything else, all of it is hidden
    if TIMESTAMP.fullmatch(value.strip()):
        return True
    rest = MACHINE_SHAPES.sub("", value)
    return rest != value and count_digits(rest) < 3


def _person_lean(text: str, start: int, end: int) -> float:
    word = text[start:end].strip()
    if NAME.fullmatch(word) and not FIELD.match(text, end):
        return WRITTEN_AS_NAME
    return OTHER_WORD


def _is_plain(words: str) -> bool:
    """Like "about invoice 5521". A capital letter may be a name, and a long number an account."""
    return words.islower() and not any(
        count_digits(word) and count_digits(word) + count_letters(word) >= MIN_ACCOUNT
        for word in words.split()
    )


def _around_paths(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """An address without the file paths. One with a digit stays, it may be "12-elm-road.pdf"."""
    edges = [start]
    for path in PATH.finditer(text, start):
        if path.start() >= end:
            break
        if PATH_END.search(path[0]) and not count_digits(path[0]):
            edges += path.span()
    parts: list[tuple[int, int]] = []
    for first, last in zip(edges[::2], [*edges[1::2], end], strict=True):
        # The last path can end after what was found
        value = text[first:last] if first < last else ""
        # Reason: without its second quote, a tool's answer can't be read
        lone = '"' if value.count('"') == 1 else ""
        after = first + len(value.rstrip(f" ({lone}"))
        before = len(value) - len(value.lstrip(f" ,;:){lone}"))
        parts.append((first + before, after))
    return [(first, last) for first, last in parts if first < last]


def values_at(text: str, start: int, end: int, kind: str) -> list[tuple[int, int]]:
    """Where the value itself is, without the words and marks the model took along."""
    parts = [(start, end)]
    if kind == "account":
        # Reason: '5521" or "5522' are two numbers, and nobody finds them again as one
        parts = [m.span() for m in UNQUOTED.finditer(text, start, end) if m["value"]]
    if kind == "email" and _is_plain(EMAIL.sub("", text[start:end])):
        parts = [match.span() for match in EMAIL.finditer(text, start, end)] or parts
    if kind == "person" and (short := CONTRACTION.match(text, start, end)):
        parts = [(short.end(), end)]
    if kind == "address":
        parts = _around_paths(text, start, end)
    # Reason: the model takes the end of a sentence for part of an address
    marks = " " if kind == "secret" else " .,;:!?"
    spans = [
        (
            last - len(text[first:last].lstrip()),
            first + len(text[first:last].rstrip(marks + "\n\t")),
        )
        for first, last in parts
    ]
    return [(first, last) for first, last in spans if first < last]


def is_believable(text: str, start: int, end: int, kind: str, margin: float) -> bool:
    """Whether what the model found is worth hiding.

    Args:
        text: The whole text
        start: Where the found value starts
        end: Where it ends
        kind: What the model takes it for
        margin: How far the model's score for it is above "nothing"; often below 0

    """
    value = text[start:end]
    if kind not in ("email", "phone") and _is_machine(text, start, end):
        return False
    if kind in ("account", "secret") and MACHINE.search(value) and margin <= 0:
        return False
    if kind in ("account", "secret") and margin <= -UNLABELLED:
        around = text[max(0, start - LABEL_REACH) : end + LABEL_REACH]
        if not LABEL.search(around):
            return False
    match kind:
        case "person":
            if value.strip(" .,:;@").lower() in NOT_PEOPLE:
                return False
            if count_letters(value) == 0 or DAYS.fullmatch(value):
                return False
            return margin > -_person_lean(text, start, end)
        case "address":
            return count_letters(value) > 2
        case "account":
            size = count_digits(value) + count_letters(value)
            # Reason: "wire 75" is an amount
            numbers = "".join(part for part in value.split() if count_digits(part))
            return size >= MIN_ACCOUNT and len(numbers) > 2
        case _:
            return True
