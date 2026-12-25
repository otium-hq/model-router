from pathlib import Path

import pytest
from pydantic import JsonValue

from src.redaction.conceal import conceal
from src.redaction.public import read_lines, without_public
from src.redaction.standins import StandIns
from src.redaction.text import Span

OURS = "The front desk (Janus) answers missed calls."


def _janus(text: str) -> list[Span]:
    """Stands in for the name model."""
    first = text.find("Janus")
    return [Span(start=first, end=first + 5, kind="person")] if first >= 0 else []


@pytest.mark.parametrize(
    ("messages", "hidden"),
    [
        ([("system", OURS)], False),
        ([("system", f"# AGENTS.md\n{OURS}\nMore.")], False),
        ([("system", f"{OURS} He lives next door.")], True),
        ([("system", "- Neighbour: Janus")], True),
        ([("tool", f"# SKILL.md\n{OURS}")], False),
        ([("system", OURS), ("tool", "Janus\nphoned")], True),
        ([("system", OURS), ("user", "Call my brother Janus")], True),
    ],
)
def test_only_our_own_lines_are_public(
    messages: list[tuple[str, str]], hidden: bool
) -> None:
    """The front desk got a made-up name in the assistant's own instructions."""
    # arrange
    chat: list[JsonValue] = [{"role": role, "content": text} for role, text in messages]
    detectors = [without_public(_janus, frozenset({OURS}))]
    # act
    sent = str(conceal({"messages": chat}, detectors, StandIns(b"1")))
    # assert
    assert ("Janus" not in sent) == hidden


def test_what_the_owner_or_an_agent_writes_is_never_public(tmp_path: Path) -> None:
    """Their notes sit in the same folder as our prompts."""
    # arrange
    (tmp_path / "assistant").mkdir()
    (tmp_path / "assistant" / "SOUL.md").write_text(f"{OURS}  \n\n")
    for name in ("USER.md", "MEMORY.md", "IDENTITY.md"):
        (tmp_path / "assistant" / name).write_text("Neighbour: Grace")
    # act
    actual = read_lines([tmp_path])
    # assert
    assert actual == {OURS}


def test_a_missing_prompt_folder_stops_the_start(tmp_path: Path) -> None:
    """Else the names come back in our instructions and nobody notices."""
    with pytest.raises(FileNotFoundError):
        read_lines([tmp_path / "gone"])
