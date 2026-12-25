"""IDs by shape, IDs next to their name, and the net for long numbers."""

import re
from typing import Final

from src.redaction import checks
from src.redaction.near import cells_under, find_near, near
from src.redaction.text import CAMEL_START, Span

SEP: Final = r"(?:[ ]{1,3}|[.\-/])?"
WRAP: Final = (
    r"(?:-?\n {0,8}|[ ]{1,3}|[.\-/])?"  # a PDF breaks long values across lines
)
START: Final = r"(?i)(?<![A-Z0-9])"
END: Final = r"(?![A-Z0-9])"


def _shape(*chunks: str) -> re.Pattern[str]:
    return re.compile(START + SEP.join(chunks) + END)


MONTH_DAY: Final = r"(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])"
OMO: Final = "[0-9L-NP-V]"  # Italy swaps digits for letters when two codes collide
MBI: Final = "[AC-HJKMNP-RT-Y]"
WITH_DIGIT: Final = r"(?=[A-Z]*\d)"
# Reason: only IDs with letters in them. All-digit IDs of 7+ digits are the net's job
SHAPES: Final = {
    # Mexico
    _shape(r"[A-Z]{4}\d{6}[HMX][A-Z]{5}[A-Z0-9]\d"): None,
    _shape("[A-ZÑ&]{3,4}", rf"\d{{2}}{MONTH_DAY}", f"{WITH_DIGIT}[A-Z0-9]{{3}}"): None,
    # UK, Ireland
    _shape("[A-Z]{2}", r"\d{2}", r"\d{2}", r"\d{2}", "[A-D]"): None,
    _shape("[A-Z9]{5}", r"\d[0156]\d[0-3]\d\d", f"{WITH_DIGIT}[A-Z9]{{2}}[A-Z0-9]{{3}}"): None,
    _shape(r"\d{7}", "[A-W][A-IW]?"): checks.irish_pps,
    # Spain, Italy, France
    _shape("[XYZ]?", r"\d{7,8}", "[A-Z]"): checks.spanish_letter,
    _shape("[A-Z]{3}", "[A-Z]{3}", f"{OMO}{{2}}[A-EHLMPRST]{OMO}{{2}}", f"[A-Z]{OMO}{{3}}[A-Z]"): None,
    _shape("IT", r"\d{11}"): None,
    _shape("[12]", r"\d{2}", r"[0-4]\d", r"2[AB]", r"\d{3}", r"\d{3}", r"(?:\d{2})?"): None,
    # Sweden, for people over 100. Germany, Finland
    _shape(r"(?:\d{2})?\d{6}\+\d{4}"): None,
    _shape("[A-Z]", r"\d{3}", r"\d{3}", r"\d{3}"): checks.german_insurance,
    _shape(r"\d{2}", r"\d{6}", "[A-Z]", r"\d{3}"): None,
    _shape(r"\d{6}[-+A-FU-Y]\d{3}[0-9A-Y]"): checks.finnish_code,
    # India, Singapore, US Medicare
    _shape(r"[A-Z]{5}\d{4}[A-Z]"): None,
    _shape(r"\d{4}:\d{4}:\d{4}"): None,
    _shape(r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]"): None,
    _shape(r"[STFGM]\d{7}[A-Z]"): None,
    _shape(rf"[1-9]{MBI}[A-Z0-9]\d", rf"{MBI}[A-Z0-9]\d", rf"{MBI}{{2}}\d{{2}}"): None,
    _shape("[A-HJ-NPR-Z0-9]{17}"): checks.vin,
    # passport machine-readable lines
    re.compile(r"(?<![A-Z0-9<])(?=[A-Z0-9<]*<<)[A-Z0-9<]{28,45}(?![A-Z0-9]|<(?!/))"): None,
}  # fmt: skip
IBAN: Final = re.compile(rf"{START}[A-Z]{{2}}\d{{2}}(?:{WRAP}[A-Z0-9]){{11,30}}")
# 16 digits, Amex with 15, Diners with 14
CARD: Final = re.compile(
    rf"(?<!\d)(?:[2-6]\d{{3}}(?:{WRAP}\d{{4}}){{3}}|3[47]\d\d{WRAP}\d{{6}}{WRAP}\d{{5}}"
    rf"|3[0689]\d\d{WRAP}\d{{6}}{WRAP}\d{{4}})(?!\d)"
)
NAMES: Final = r"""passports?|pasaporte|passeport|passaporto|reisepass|(?:personal)?ausweis\w*|licen[cs]e|licencia
|permis|f[uü]hrerschein|id ?card|identity ?card|id[ _-]?(?:number|no|nr)|national[ _-]?id|thai[ _-]?id|government[ _-]?id
|tax ?_?-?id|dni|nie|nif|nss|cpf|cnpj|curp|bsn|ssn|social(?: security)?|itin|nir|s[eé]cu|nhs|nino|pps|medicare|medicaid
|mbi|npi|dea|aadhaar|gstin|pesel|hetu|cpr|ahv|nric|tfn|abn|acn|rrn|mrz|vin|tc[ _]?kimlik|codice[ _]?fiscale|partita[ _]?iva
|steuer\W?_?(?:id|nummer)|versicher\w*|rentenversicherung\w*|rijksregisternummer|personnummer|f[øo]dselsnummer
|insurance|assurance|seguro|polic[yi]e?|p[oó]liza|member(?:ship)?|subscriber|patient|mrn|claim|iban|account|acct|cuenta
|compte|konto|clabe|routing|aba|sort ?code|bsb|ifsc""".replace("\n", "")  # fmt: skip
WEAK_NAMES: Final = (
    "ein|sin|tin|fin|pan|rfc"  # also ordinary words, so they need a longer number
)
# Reason: chunks never give characters back and need a separator between them, or a long digit run takes forever
CHUNK: Final = r"(?=[A-Z]{0,30}\d)[A-Z0-9]++"
GAP: Final = r"(?:[ ]{1,3}|[.\-/])"
WRAPPED_GAP: Final = r"(?:-?\n {0,8}|[ ]{1,3}|[.\-/])"
VALUE: Final = (
    rf"(?:[A-Z]{{1,5}}{GAP})?{CHUNK}(?:{WRAPPED_GAP}{CHUNK}){{0,9}}(?:{GAP}[A-Z]{{1,2}})?{END}"
)
NAMED: Final = near(NAMES, VALUE)
WEAK_NAMED: Final = near(WEAK_NAMES, VALUE)
YEAR: Final = re.compile(r"(?:19|20)\d{2}")
# "terms 2026" after "policy". The number may still come on the next line
WORD_AND_YEAR: Final = re.compile(r"[A-Za-z][a-z]+ (?:19|20)\d{2}(?:\n *|$)")

LONG: Final = re.compile(
    rf"(?i)(?<![\w.@])(?<!\w-)(?:(?-i:[A-Z]{{1,5}})[ -]|[A-Z]{{1,5}}-)?{CHUNK}(?:{GAP}{CHUNK}){{0,8}}(?:-[A-Z]{{1,3}})?(?![\w@])"
)
DATE_OR_TIME: Final = re.compile(
    r"(?:19|20)\d{2}[-/.]?(?:0[1-9]|1[0-2])[-/.]?(?:0[1-9]|[12]\d|3[01])(?:[T ]\d\d|T?[0-2]\d[0-5]\d(?:[0-5]\d)?Z?)?"
    r"|\d{1,2}[-/.]\d{1,2}[-/.](?:19|20)\d{2}|1[678]\d(?!0[1-9]|1[0-2])\d{10}"  # milliseconds, unless it reads as a French or Romanian ID
)
DECIMAL: Final = re.compile(r"\d{1,3}\.\d+|\d+\.\d{1,2}")
LAN: Final = re.compile(r"(?:10|127|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d+)+")
UUID: Final = re.compile(
    r"(?i)(?<!\w)[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?!\w)"
)
# Reason: the model has to compute with sizes, counts and times
CALM: Final = (
    r"(?:size|bytes?|length|offset|time ?stamp|ts|time|ms|epoch|created|updated|modified|expires?|duration|elapsed"
    r"|count|total|seq|sequence|rows|lines|tokens|build|version|port|width|height|seed|commit|sha|bit ?rate)(?:[ _]at)?"
)
CALM_BEFORE: Final = re.compile(rf"(?i){CAMEL_START}{CALM}\W{{0,4}}$")
CALM_HEADER: Final = re.compile(rf"(?i){CAMEL_START}(?P<label>{CALM})(?![a-z])")
DIMENSIONS: Final = re.compile(r"\d{2,5}x\d{2,5}")
CALM_AFTER: Final = re.compile(
    r"(?i) ?(?:bytes?|[kmgt]i?b|bits?|rows?|lines?|people|users?|items?|records?|tokens?|files?|steps?|ms|ns|us|µs"
    r"|sec\w*|usd|eur|gbp|dollars?|euros?|km|kg|kwh?)(?![a-z])"
)


def _calm(text: str, found: re.Match[str]) -> bool:
    return any(
        (
            CALM_BEFORE.search(text[max(0, found.start() - 24) : found.start()]),
            CALM_AFTER.match(text, found.end()),
            DATE_OR_TIME.fullmatch(found[0]),
            DECIMAL.fullmatch(found[0]),
            LAN.fullmatch(found[0]),
            DIMENSIONS.fullmatch(found[0]),
        )
    )


def shapes(text: str) -> list[Span]:
    """IDs with a shape of their own, checked where they have a check digit."""
    return (
        [
            Span(start=found.start(), end=found.end(), kind="government_id")
            for pattern, check in SHAPES.items()
            for found in pattern.finditer(text)
            if check is None or check(re.sub(r"[ .\-/]", "", found[0]).upper())
        ]
        + [
            Span(start=found.start(), end=checks.iban_end(found), kind="account")
            for found in IBAN.finditer(text)
            if checks.iban_end(found) > found.start()
        ]
        + [
            Span(start=found.start(), end=found.end(), kind="card")
            for found in CARD.finditer(text)
            if checks.luhn(found[0])
        ]
    )


def _without_year(found: re.Match[str]) -> tuple[int, int]:
    """Where the value starts and ends, without a "terms 2026" in front."""
    start, end = found.span("value")
    year = WORD_AND_YEAR.match(found["value"])
    return start + (year.end() if year else 0), end


def named(text: str) -> list[Span]:
    """Anything with 4+ digits near an ID's name."""
    found_near = [(found, 4) for found in find_near(text, NAMED)] + [
        # Reason: "ein 1284" is German for "a 1284"
        (found, 7 if checks.count_letters(found["value"]) < 4 else 4)
        for found in find_near(text, WEAK_NAMED)
    ]
    return [
        Span(start=start, end=end, kind="account")
        for found, digits in found_near
        for start, end in [_without_year(found)]
        if checks.count_digits(text[start:end]) >= digits
        and not DATE_OR_TIME.fullmatch(text, start, end)
        and not CALM_AFTER.match(text, end)
        and not (start == found.start() and YEAR.fullmatch(text, start, end))
    ]


def long_numbers(text: str) -> list[Span]:
    """The net: any token with 7+ digits that isn't a date, size, count, hash or decimal."""
    skipped = {i for found in UUID.finditer(text) for i in range(*found.span())}
    skipped |= {i for cell in cells_under(text, CALM_HEADER) for i in range(*cell)}
    return [
        Span(start=found.start(), end=found.end(), kind="number")
        for found in LONG.finditer(text)
        if checks.count_digits(found[0]) >= 7
        and checks.count_letters(found[0]) <= 6
        and found.start() not in skipped
        and not _calm(text, found)
    ]
