"""The family's own surnames, from a file in the home. Found by spelling alone, so the name model can't miss one."""

import re
from pathlib import Path
from typing import Final, Optional

from src.redaction.conceal import Detector
from src.redaction.first_names import plain
from src.redaction.text import Span
from src.redaction.wallets import SEED_WORDS

# Reason: "García" can be written with its accent as a character of its own
WORD: Final = re.compile(
    r"[^\W\d_](?:[\u0300-\u036f'\u2019]*[^\W\d_])*[\u0300-\u036f]*"
)
POSSESSIVE: Final = re.compile(r"['\u2019][sS]$")
# "de la Cruz" is only Cruz
PARTICLES: Final = frozenset(
    "de la las los del y e da das do dos di du le van von der den ter ten el al bin".split()  # noqa: SIM905
)
# Surnames that are also normal words, besides the 2,048 in SEED_WORDS. Those need a capital
WORDS: Final = SEED_WORDS.keys() | set(
    """archer ash baker banks barber barker bell bird bishop black bloom booth bowman brewer bridges brook brooks brown bull
    burns bush butcher butler carpenter carter carver chambers chandler church clay cole constable cook cooper cross dean diamond
    drake draper drew driver field fields finch fisher flowers ford forest forester fowler fox french frost gardener gardner
    glover gold golden goldsmith grant graves gray green greene grey grove hall hammer hardy harper hart hawk hayes hays heath
    hill holly holmes hood hope hopper horn house hunt hunter judge kitchen knight lake lamb lane law lawn little long love major
    marks marsh marshall mason may mercer mills miner moody moon moss nice noble page painter park parker parks parson pike piper
    plumber pollard pool pope porter potter power powers price prince proctor quick rich rivers rose rush sadler sands savage
    sawyer sharp shepherd short silver singer skinner slater small smith snow sparks spencer spicer spring steel stone strong
    summer summers swan swift tanner taylor temple thatcher turner tyler underwood usher violet waters weaver webb weeks wells
    west wheeler white wilder winter winters wise wolf wood woods worth young
    abad alegre amor arroyo barba barrera barrio blanco bravo cabello cabeza cabrera calle calvo campo campos cano castillo cerda
    cordero corona cortes crespo cruz cuesta delgado duro escudero espada espejo esperanza flores fuente fuentes gallego gallo
    guerra guerrero herrera herrero hidalgo hierro iglesias izquierdo jurado leon llano llave lobo luna madera marin marques mayor
    medina mesa molina molinero montes mora moral morales moreno naranjo navarro nieto nieves olmo pan pardo paredes parra pastor
    paz pena pinto plata plaza prado puente puerta rey reyes rico rio rios robles rojas rojo roman romero rosa rosales rosario
    rubio salas salinas santos serrano sierra silva sol soler soto tapia toro torre torres trigo valle vega vela vera verde vidal
    zapata zapatero""".split()  # noqa: SIM905
)
# Up to this long, small letters are too often something else, like <li>
SHORT: Final = 3


def _key(word: str) -> str:
    return re.sub(r"['\u2019]", "", plain(word))


def read_family(path: Optional[Path]) -> frozenset[str]:
    """The surnames in the file, one per line.

    Args:
        path: The file. "García López" on one line is two names, each hidden on its own

    Raises:
        SystemExit: If there's no name to hide, with the reason in one line

    """
    if path is None:
        raise SystemExit("family_names: not set, and the model isn't in the home")
    try:
        lines = path.read_text().splitlines()
    except (OSError, UnicodeDecodeError) as error:
        # Reason: the error's own text could quote the file
        raise SystemExit(
            f"family_names: can't read {path}: {type(error).__name__}"
        ) from None
    names: set[str] = set()
    for line in lines:
        words = [_key(word[0]) for word in WORD.finditer(line)]
        if len(words) > 1:
            words = [word for word in words if word not in PARTICLES]
        names.update(word for word in words if len(word) > 1)
    if not names:
        raise SystemExit(f"family_names: no surname in {path}")
    return frozenset(names)


def family_finder(names: frozenset[str]) -> Detector:
    """Finds these names with any accents and capitals, and normal words only with a capital."""

    def is_family(word: str) -> bool:
        key = _key(word)
        is_word = len(key) <= SHORT or key in WORDS
        return key in names and not (is_word and word.islower())

    def find(text: str) -> list[Span]:
        spans: list[Span] = []
        for found in WORD.finditer(text):
            for word in (found[0], POSSESSIVE.sub("", found[0])):
                if is_family(word):
                    end = found.start() + len(word)
                    spans.append(Span(start=found.start(), end=end, kind="family"))
                    break
        return spans

    return find
