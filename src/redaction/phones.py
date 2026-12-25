"""Made-up phone numbers, and phone numbers without their country."""

import random
import re
from typing import Final

# Reason: a model that's told "in London" stops at a number from Ohio
COUNTRY: Final = re.compile(
    r"\(?(?:\+|00)\s?(?P<country>[17]|2[07]|3[0-469]|4[013-9]|5[1-8]|6[0-6]|8[1246]|9[0-58]|[2-9]\d\d)\)?[ .-]?"
)


def made_up_phone(value: str, rng: random.Random) -> str:
    """Nobody's: 555-01xx is set aside for fiction in North America, and no area code is 000."""
    area, last = rng.randint(200, 999), rng.randint(0, 99)
    abroad = COUNTRY.match(value)
    if abroad and abroad["country"] == "1":
        return f"+1 {area} 555 01{last:02}"
    if abroad:
        return f"+{abroad['country']} 000 {area} {rng.randint(0, 9999):04}"
    if value.startswith("("):
        return f"({area}) 555-01{last:02}"
    digits = re.sub(r"\D", "", value)
    if value.isdigit():
        return (
            f"{area}55501{last:02}" if len(digits) == 10 else f"1{area}55501{last:02}"
        )
    return f"{area} 555 01{last:02}"


def with_local_phones(values: dict[str, str]) -> dict[str, str]:
    """Adds each phone number without its country, which models put in a field of its own."""
    local: dict[str, str] = {}
    for stand_in, real in values.items():
        made_up, own = COUNTRY.match(stand_in), COUNTRY.match(real)
        if made_up and own:
            local[stand_in[made_up.end() :]] = real[own.end() :]
    return local | values
