"""Check digits. The Finnish, German, IBAN and VIN sums follow Microsoft Presidio's recognizers.

Presidio is MIT licensed: Copyright (c) Presidio Contributors. Full text in licenses/presidio.txt.
"""

import re
from typing import Final

SPANISH: Final = "TRWAGMYFPDXBNJZSQVHLCKE"
FINNISH: Final = "0123456789ABCDEFHJKLMNPRSTUVWXY"
VIN_VALUES: Final = dict(
    zip("ABCDEFGHJKLMNPRSTUVWXYZ", map(int, "12345678123457923456789"), strict=True)
)
VIN_WEIGHTS: Final = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)

# IBAN length per country, from the SWIFT registry, version 101
IBAN_SIZES: Final = {
    country: int(size)
    for country, size in re.findall(
        r"([A-Z]{2})(\d\d)",
        """
    AD24 AE23 AL28 AT20 AZ28 BA20 BE16 BG22 BH22 BI27 BR29 BY28 CH21 CR22 CY28
    CZ24 DE22 DJ27 DK18 DO28 EE20 EG29 ES24 FI18 FK18 FO18 FR27 GB22 GE22 GI23
    GL18 GR27 GT28 HN28 HR21 HU28 IE22 IL23 IQ23 IS26 IT27 JO30 KW30 KZ20 LB28
    LC32 LI21 LT20 LU20 LV21 LY25 MC27 MD24 ME22 MK19 MN20 MR27 MT31 MU30 NI28
    NL18 NO15 OM23 PK24 PL28 PS29 PT25 QA29 RO24 RS22 RU33 SA24 SC31 SD18 SE24
    SI19 SK24 SM27 SO23 ST25 SV28 TL23 TN24 TR26 UA29 VA22 VG24 XK20 YE30
        """,
    )
}


def count_digits(text: str) -> int:
    """Count the digits in a value."""
    return sum(char.isdigit() for char in text)


def count_letters(text: str) -> int:
    """Count the letters in a value."""
    return sum(char.isalpha() for char in text)


def luhn(value: str) -> bool:
    """Every second digit from the right is doubled."""
    digits = [int(char) for char in value if char.isdigit()]
    return (
        sum(
            sum(divmod(digit * (1 + i % 2), 10))
            for i, digit in enumerate(reversed(digits))
        )
        % 10
        == 0
    )


def spanish_letter(value: str) -> bool:
    """DNI and NIE end in a letter worked out from the number."""
    number = value[:-1].translate(str.maketrans("XYZ", "012"))
    return SPANISH[int(number) % 23] == value[-1]


def irish_pps(value: str) -> bool:
    """PPS numbers end in a check letter, and sometimes a second letter."""
    total = sum(
        int(digit) * weight
        for digit, weight in zip(value[:7], range(8, 1, -1), strict=True)
    )
    second = 9 * (ord(value[8]) - 64) if len(value) == 9 and value[8] != "W" else 0
    return "WABCDEFGHIJKLMNOPQRSTUV"[(total + second) % 23] == value[7]


def finnish_code(value: str) -> bool:
    """The last character is the number modulo 31. The century sign may be stripped with other separators."""
    digits = value[:6] + value[-4:-1]
    return digits.isdigit() and FINNISH[int(digits) % 31] == value[-1]


def german_insurance(value: str) -> bool:
    """The first letter counts as two digits, then every other digit is doubled."""
    digits = f"{ord(value[0]) - 64:02}{value[1:9]}"
    total = sum(
        sum(divmod(int(digit) * (1 + i % 2), 10)) for i, digit in enumerate(digits)
    )
    return total % 10 == int(value[9])


def vin(value: str) -> bool:
    """The ninth character is a weighted sum modulo 11."""
    if value.isdigit() or value.isalpha():
        return False
    total = sum(
        (int(char) if char.isdigit() else VIN_VALUES[char]) * weight
        for char, weight in zip(value, VIN_WEIGHTS, strict=True)
    )
    return "0123456789X"[total % 11] == value[8]


def iban_end(found: re.Match[str]) -> int:
    """Where a real IBAN stops, or the match's start if there isn't one.

    Reason: written with spaces, the pattern can run on into the next words,
    and without the country's length one hash in 97 passes the checksum.
    """
    ends = [i + 1 for i, char in enumerate(found[0]) if char.isalnum()]
    size = IBAN_SIZES.get(found[0][:2].upper(), 0)
    if (
        not 0 < size <= len(ends)
        or found.string[found.start() + ends[size - 1] :][:1].isalnum()
    ):
        return found.start()
    end = ends[size - 1]
    value = re.sub(r"[^A-Za-z0-9]", "", found[0][:end]).upper()
    valid = int("".join(str(int(char, 36)) for char in value[4:] + value[:4])) % 97 == 1
    # Reason: a mistyped IBAN is still private
    return found.start() + end if valid or count_digits(value) >= 10 else found.start()
