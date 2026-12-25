"""Links and email addresses in a text."""

import re
from typing import Final

LINK: Final = re.compile(r"[\w.+-]+@[\w.-]+|(?:\b\w+://|\bwww\.)[^\s|<>\"{}\[\]\\^`]+")


def trimmed(link: str) -> str:
    """Without the sentence around it."""
    return link.rstrip(".,;:!?)'*_").casefold()


def links_in(text: str) -> set[str]:
    """Every link in it, trimmed."""
    return {trimmed(link[0]) for link in LINK.finditer(text)}
