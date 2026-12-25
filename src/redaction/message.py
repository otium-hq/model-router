"""In a message about a password or a code, whatever looks like one goes, wherever it stands."""

import re
from collections.abc import Iterator
from typing import Final

from src.redaction.codes import CODE, DIGITS
from src.redaction.evidence import MACHINE_SHAPES
from src.redaction.reach import PASSWORD
from src.redaction.text import Span

# Reason: a long page isn't one message, so only the text around the label counts
REACH: Final = 300
LABEL: Final = re.compile(
    # Reason: in a path or a name like token_pin.py it's no message about one
    rf"(?i)(?<![/_.-])(?:{PASSWORD}|(?<![a-z])(?:passwords|passcodes|pins|logins)(?![a-z])|{CODE})(?![/_-]\w|\.\w)"
)
# Reason: "code" alone means a program as often as a secret
BARE_CODE: Final = re.compile(
    r"(?i)(?<![a-z-])(?<!error )(?<!exit )(?<!status )(?<!source )(?<!dress )(?<!zip )(?<!area )(?<!country )(?<!postal )(?<!promo )"
    r"(?<!qr )(?<!bar )(?<!colour )(?<!color )(?<!discount )(?<!product )(?<!response )(?<!icd-10 )(?<!icd )(?<![\"'/_.])(?<!billing )(?:codes['\u2019]|code['\u2019]s|codes(?=[: ,.])|code(?![\"':]))"
    r"(?![a-z\"'/_]|\.\w| (?:review|base|freeze|block|change(?!d)|quality|path|style|coverage|snippet|sample))"
)
PROGRAM: Final = re.compile(
    r"(?i)(?<![a-z])(?:line|lines|commit|pull request|pr|merge|python|rust|javascript|function|compiles?|throws?|refactor\w*|tests|repo|bug"
    r"|stack ?trace|exception|hash(?:es|ed|ing)?|argon2\w*|bcrypt|characters|deploy\w*|utf-?8|src|api|tickets?|chapter)(?![a-z])|\w\.(?:py|js|ts|rs|go|c|java|html)(?!\w)"
)
MIXED: Final = re.compile(
    r"(?<![^\s\"'`(\[>:=*])(?=[^\s\"'`<>]{0,40}[A-Za-z])(?=[^\s\"'`<>]{0,40}[\d!#$%^&*+=~])[^\s\"'`<>(),;/\\]{6,60}(?![^\s\"'`)\],;<])"
    r"|(?<![\w#])\d{2,6}[#*!&]\d{1,4}(?!\w)"
)
# "sha256", "ISO27001", "x86_64", "user_password2", "handler_v2.py", "key=value", "$HOME", "--flag", "4th", emails and links
NAME_IN_CODE: Final = re.compile(
    r"[a-z]{2,7}-?\d{1,3}(?:id)?|[A-Z]{2,5}-?\d{1,5}|[a-z]+\d+_\d+|[a-z\d]+_[a-z_]+\d?|[A-Z\d]+_[A-Z_\d]+|[a-z]+(?:[-_][a-z]+)+[-_]?\d{1,2}|[0-9a-f]{7,}|[A-Z]\d\d\.\d+|[A-Z]{2,5}#\d+|\d{4}-\d\d-\d\dT.*|(?i:[a-z]+(?:[-_.][a-z\d]+)*\.[a-z]{1,4}"
    r"|[\w.-]+=.*|\d{1,4}[a-z]{1,3}|[\w.+-]+@[\w.-]+|--?[\w-]+=?.*|[\d:.-]+[a-z]{0,2}|[$%]\{?\w+\}?.?|0x[\da-f]+|\w+://.*|[a-z'-]+[!*]+)[.:!?*]*"
)
NUMBER: Final = re.compile(
    rf"(?!(?:19|20)\d\d(?!\d))(?:{DIGITS}|(?<![\w/.-])(?=[A-Z]*\d)(?=\d*[A-Z])[A-Z0-9]{{5,10}}(?![\w/.-]))"
)
COUNTED_BEFORE: Final = re.compile(
    r"(?i)(?:[$€£¥#]|(?<![a-z])(?:lines?|page|pr|issue|port|step|error|version|build|tickets?:?|order|room|chapter|flight|route|bus|rfc|year|model|total"
    r"|until|by|after|from)|(?-i:[A-Z][a-z]+, [A-Z]{2})) ?$"
)
COUNTED_AFTER: Final = re.compile(
    r"(?i) ?(?:%|[kmgt]?b(?![a-z])|px|ms|s(?![a-z])|h(?![a-z])|km|kg|m(?![a-z])|usd|eur|kr|dollars|euros|pounds|yen|views|people|users|items|times|bytes|bits"
    r"|rounds|iterations|characters|lines|rows|words|points|steps|photos|visitors|a\.?m|p\.?m|o'clock|(?:sec|min|hour|day|week|month|year)\w*)(?![a-z])"
)


def _windows(text: str) -> Iterator[tuple[int, int]]:
    """The text around each label, joined where it overlaps."""
    labels = [label.span() for label in LABEL.finditer(text)]
    labels += [
        code.span()
        for code in BARE_CODE.finditer(text)
        if not PROGRAM.search(text, max(0, code.start() - REACH), code.end() + REACH)
    ]
    start, end = 0, 0
    for label_start, label_end in sorted(labels):
        if label_start - REACH > end:
            yield start, end
            start = label_start - REACH
        end = label_end + REACH
    yield start, min(end, len(text))


def _is_counted(text: str, start: int, end: int) -> bool:
    before = text[max(0, start - 20) : start]
    return (
        COUNTED_BEFORE.search(before) is not None
        or COUNTED_AFTER.match(text, end) is not None
    )


def in_message(text: str) -> list[Span]:
    """Mixed tokens, and runs of 4 to 8 digits that count nothing."""
    spans: list[Span] = []
    for start, end in _windows(text):
        for found in MIXED.finditer(text, start, end):
            token = found[0].strip("*")
            if not NAME_IN_CODE.fullmatch(token) and not MACHINE_SHAPES.fullmatch(
                token
            ):
                spans.append(Span(start=found.start(), end=found.end(), kind="secret"))
        if PROGRAM.search(text, start, end):
            continue
        spans += [
            Span(start=found.start(), end=found.end(), kind="secret")
            for found in NUMBER.finditer(text, start, end)
            if not _is_counted(text, *found.span())
        ]
    return spans
