"""Passwords that sit further from their label, the way people write to each other."""

import re
from collections.abc import Iterator
from typing import Final

from src.redaction.secrets import PLACEHOLDER
from src.redaction.text import Span

PASSWORD: Final = (  # nosec B105: a pattern
    r"(?<![a-z])(?:pass(?:word|wd|phrase|code)|pwd?|pw|\w{0,12}passwort|kennwort|contrase[nñ]a|mot de passe|senha|wachtwoord|(?:wi-?fi|wlan|network|netzwerk|router)[ -]?(?:key|code|schlüssel))(?![a-z])(?: (?:new|old|nueva|actual|vieja|nova|neue|alte)(?![a-z]))?"  # noqa: S105
)
# "for the tv", "on the shelf", ", the long one,", but not "password manager"
ASIDE: Final = (
    r"(?:(?:,| ?\(| (?:hasn't|has|didn't|for|on|of|at|in|to|from|we|i|you|that|which|and|she|he|they|del?|du|des|la|le|für|vom|am|im)\b)[^\n?!]{0,60}?)?"
)
IS: Final = (
    r"(?:(?: ?\([^()\n]{1,30}\))? ?[:=]|\)? (?:is|was|are|(?:will|should|would|could|might|must|has to) be|became|becomes|remains|stays|still|now"
    r"|ist|war|lautet|bleibt|es|era|ser[aá]|est|sera|é|è)(?!\w)|(?:'s(?: still| now)?|\)?[,;.]? (?:it|that|this|which)(?:'?s| is| was)) )"
)
HEDGE: Final = (
    r"(?: (?:still|now|just|currently|probably|simply|actually|always|again|only|noch|jetzt|immer|todav[ií]a|ahora|encore|toujours)(?!\w)){0,2}"
)
QUOTED: Final = r"\"[^\"\n]{4,60}\"|'[^'\n]{4,60}'(?!\w)|`[^`\n]{4,60}`"
WORD: Final = rf"(?:{QUOTED}|[^\s\"'`<>|(),]{{4,200}}+)"
# Reason: without a verb in front, only a digit or a symbol tells a password from the next word
ODD: Final = r"(?=[^\s\"'<>|,]{0,60}[\d!#$%&*+=^_~@])[^\s\"'<>|(),]{4,200}+"
# What follows "the password is" when it's not the password
TALK: Final = frozenset(
    """abgelaufen about above accepted already also asked available because been being below better blank case 
    case-sensitive changed complex compromised correct correct correcta could denied different disabled displayed 
    does easy empty enabled encrypted entered erforderlich expired exposed falsch false faux fine forgotten from 
    generated going gone good hard hashed have here hidden important impossible incorrect incorrecta invalid kept 
    known leaked less long lost managed mandatory masked mine missing more must necessary needed never nicht none 
    null obligatoire okay okay only optional ours plain possible private protected public random readable ready 
    really rejected required reset richtig right rotated safe same saved secure sent shared short should shown 
    simple something still stored strong supposed temporary than that the their then there they this true typed 
    unchanged unique unknown updated used using valid very visible weak what when where will with working would 
    written wrong yes your""".split()  # noqa: SIM905
)
PASSWORDS: Final = tuple(
    re.compile(rf"(?i){pattern}")
    for pattern in (
        rf"{PASSWORD}{ASIDE}{IS}{HEDGE} {{0,3}}(?P<value>{WORD})",
        rf"(?<![a-z])(?:set|chang(?:e|ed|ing)|reset|updated?|switched)(?![a-z])[^\n.?!]{{0,40}}{PASSWORD}[^\n.?!]{{0,40}}? to (?P<value>{WORD})",
        # "password: I think it was X"
        rf"{PASSWORD}: (?:[\w']{{1,10}} ){{0,4}}?(?:it |that )?(?:was|is|might be|may be|could be|must be) (?P<value>{WORD})",
        # Reason: one word alone as the answer
        rf"\|[^|\n]{{0,30}}{PASSWORD}[^|\n]{{0,20}}\| ?(?P<value>{WORD}) ?\|(?=[ \r]*(?:\n(?!\|[ :-]*-)|$))",
        rf"{PASSWORD}[^\n?]{{0,40}}\?\s{{0,3}}(?:[^\n]{{0,30}}: )?(?P<value>{WORD})(?=[.!]?(?:\n|$))",
        rf"{PASSWORD}[^\n?]{{0,40}}\?\s{{0,3}}[^\n]{{0,50}}?(?<!\w)(?P<value>{QUOTED})",
        rf"(?<!\S)(?P<value>{ODD})(?:,? (?:is|was|ist|es|est|that's|as)| [-(]) ?(?:[\w'-]{{1,20}} ){{0,4}}{PASSWORD}",
        # Reason: "(was X)" can come long after the label
        rf"{PASSWORD}[^\n]{{0,100}}?(?:\((?:it )?(?:was|previously|formerly)|used to be|previously|before that(?:,? it was)?|the old one(?: was| is)?):? (?P<value>{WORD})",
    )
)
# "Login: ana@example.org / Reed_902"
LOGIN: Final = re.compile(
    r"(?i)(?<![a-z])(?:log-?in|credentials?|creds|sign-?in|user(?:name)?|wi-?fi|wlan|network|ssid)(?![a-z])[^\n:=]{0,20}[:=]? ?[^\s/:|,]{2,60}"
    rf"(?: ?[/|:](?!/) ?|, ?| with | and |,? (?:key|pass|pw|code):? )(?P<value>{ODD})"
)
# "Winter Sun 4"
WORDS_AND_DIGIT: Final = re.compile(
    rf"(?i){PASSWORD}{ASIDE}{IS} {{0,3}}(?P<value>(?-i:[A-Z])[a-z]{{2,12}}(?: (?-i:[A-Z])[a-z]{{2,12}}){{0,3}} \d{{1,4}})(?!\w)"
)
# Label and value on lines of their own. Reason: the value isn't used up, it can be followed by the next label
LABEL_LINE: Final = re.compile(
    rf"(?im)^[ \t]{{0,8}}(?:[\w'-]{{1,20}} ){{0,3}}{PASSWORD}[ \t]{{0,8}}:?[ \t]{{0,8}}\n[ \t]{{0,8}}(?P<value>[^\s\"'<>|]{{4,60}})[ \t\r]{{0,8}}$"
)
# The next field of a login form
FORM: Final = re.compile(
    r"(?i)(?:user ?name|user|e-?mail|log-?in|log ?out|sign-?in|submit|cancel|remember|forgot|notes?|name|settings|privacy|security|account|profile|continue|next|back|save|help|passwor[dt]s?|url|site|website):?"
)
PASSPHRASE: Final = re.compile(
    rf"(?i)(?<![a-z])pass ?phrase{ASIDE}{IS} {{0,3}}(?P<value>[a-z]{{3,12}}(?:[ -][a-z]{{3,12}}){{2,9}})(?![a-z])"
)
MORE_PASSWORDS: Final = re.compile(
    rf"(?i)(?:,? (?:or|oder|ou) (?:maybe |perhaps )?|,? (?:and|but|or) (?:mine|yours|his|hers|ours|theirs|it) (?:is|was|could be|might be) |,? ?(?:and |but )?(?:on|for|in|at|the)(?!\w)[^\n.?!]{{1,40}}? (?={ODD}))(?P<value>{WORD})"
)

# "SHA-256", "argon2", "user_password2", "key=value", "v2.3", emails
CODE_NAME: Final = re.compile(
    r"(?i)[a-z]{2,12}-?\d{1,4}|(?-i:[a-z]+(?:[-_.][a-z]+)*[-_]?\d{1,2}(?:\.[a-z]+)?)|\w+_[a-z_]+\d?|[\w.-]+=.*|v?\d+(?:\.\d+)+\w{0,4}|\d{1,4}[a-z]{1,9}|[\w.+-]+@[\w.-]+|--?[\w-]+=?.*|[\d:.-]+[a-z]{0,2}|[$%]\{?\w+\}?.?"
)


def with_more(
    text: str, first: re.Pattern[str], more: re.Pattern[str]
) -> Iterator[re.Match[str]]:
    """The value, and the ones for "on the other thing" that follow it."""
    for match in first.finditer(text):
        found: re.Match[str] | None = match
        while found is not None:
            yield found
            found = more.match(text, found.end("value"))


def is_talk(value: str) -> bool:
    """Whether it's an ordinary word that follows "the password is"."""
    bare = value.strip(".,;:!?").lower()
    return bare in TALK or len(bare) < 4 or PLACEHOLDER.fullmatch(value) is not None


def far_passwords(text: str) -> list[Span]:
    """After "the password is", the next word goes whatever it looks like."""
    return (
        [
            Span(start=found.start("value"), end=found.end("value"), kind="secret")
            for pattern in PASSWORDS
            for found in with_more(text, pattern, MORE_PASSWORDS)
            if not is_talk(found["value"])
        ]
        + [
            Span(start=found.start("value"), end=found.end("value"), kind="secret")
            for pattern in (PASSPHRASE, WORDS_AND_DIGIT)
            for found in pattern.finditer(text)
            if not is_talk(found["value"].split()[0])
        ]
        + [
            Span(start=found.start("value"), end=found.end("value"), kind="secret")
            for found in LOGIN.finditer(text)
            if not CODE_NAME.fullmatch(found["value"])
        ]
        + [
            Span(start=found.start("value"), end=found.end("value"), kind="secret")
            for found in LABEL_LINE.finditer(text)
            if not is_talk(found["value"]) and not FORM.fullmatch(found["value"])
        ]
    )
