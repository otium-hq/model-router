"""Runs real bash on our own strings: what a command gets must be the real value, and nothing else may run."""

import shutil
import subprocess  # nosec B404

import pytest

from src.redaction.shell import Fill, UnsafeSpotError, fill_command

FAKE = "Zzfake"
# Reason: the CI machine runs NixOS, no /bin/bash there
BASH = shutil.which("bash") or "bash"
AWKWARD = [
    "O'Brien",
    'pa$s`w0rd!x"\\',
    "a; touch pwned",
    "$(touch pwned)",
    "two\nlines",
]


def filled(command: str, value: str) -> str:
    """Fill every FAKE in a command."""
    starts = [i for i in range(len(command)) if command.startswith(FAKE, i)]
    return fill_command(
        command, [Fill(start=i, end=i + len(FAKE), value=value) for i in starts]
    )


def arguments(command: str) -> list[str]:
    """What `show` gets as arguments, from real bash."""
    show = "show() { printf '%s\\0' \"$@\"; }; "
    ran = subprocess.run(  # noqa: S603  # nosec B603
        [BASH, "-c", show + command],
        capture_output=True,
        text=True,
        check=True,
        env={},
    )
    return ran.stdout.split("\0")[:-1]


@pytest.mark.parametrize("value", [*AWKWARD, "Niamh Zubiri", "+1 503 555 0142"])
@pytest.mark.parametrize(
    ("command", "before", "after"),
    [
        ("show Zzfake", "", ""),
        ("show 'Zzfake'", "", ""),
        ('show "Zzfake"', "", ""),
        ("show --to=Zzfake", "--to=", ""),
        ("show 'Call Zzfake now'", "Call ", " now"),
        ("show \"it's Zzfake's\"", "it's ", "'s"),
        ("show 'say \"Zzfake\"'", 'say "', '"'),
        ("show \\'Zzfake", "'", ""),
    ],
)
def test_command_gets_the_exact_value(
    command: str, before: str, after: str, value: str
) -> None:
    """Whatever quotes the model chose."""
    assert arguments(filled(command, value)) == [before + value + after]


@pytest.mark.parametrize(
    "command",
    [
        'bash -c "show Zzfake"',
        "eval show Zzfake",
        "ssh nas show Zzfake",
        "sqlite3 a.db \"insert into x values ('Zzfake')\"",
        "python3 -c \"print('Zzfake')\"",
        "show $(show Zzfake)",
        "show `show Zzfake`",
        "show ${x:-Zzfake}",
        "show $'Zzfake'",
        "show 1 # it's\nshow Zzfake",
        "show <<EOF\nZzfake\nEOF",
        "python3 - <<'EOF'\nprint('Zzfake')\nEOF",
    ],
)
def test_awkward_value_is_refused_where_quoting_cannot_be_sure(command: str) -> None:
    """A second language or shell would read the quotes again."""
    with pytest.raises(UnsafeSpotError):
        filled(command, "O'Brien")


@pytest.mark.parametrize(
    "command",
    ['bash -c "show Zzfake"', "show $(show Zzfake)", "python3 -c \"print('Zzfake')\""],
)
def test_plain_value_goes_anywhere(command: str) -> None:
    """Nothing in it means anything to a shell."""
    assert filled(command, "niamh@example.com") == command.replace(
        FAKE, "niamh@example.com"
    )


@pytest.mark.parametrize("command", ["show Zzfake", "show 'Zzfake'", 'show "Zzfake"'])
def test_value_that_would_turn_into_an_option_is_refused(command: str) -> None:
    """--output=/etc/x9 as a title would write a file."""
    with pytest.raises(UnsafeSpotError):
        filled(command, "--output=/etc/x9")


def test_email_text_in_a_heredoc_is_filled_as_it_is() -> None:
    """The usual way an agent sends a mail."""
    command = "gog send --body-file - <<'EOF'\nHi Zzfake,\nit's fine\nEOF"

    assert filled(command, "O'Brien") == command.replace(FAKE, "O'Brien")


def test_heredoc_with_a_spaced_name_gets_no_quotes() -> None:
    """Quotes would end up in the mail."""
    command = "gog send --body-file - <<EOF\nHi Zzfake,\nEOF"

    assert filled(command, "Niamh Zubiri") == command.replace(FAKE, "Niamh Zubiri")


@pytest.mark.parametrize("value", ["a\nEOF\ntouch pwned", "EOF", "one\ntwo"])
def test_value_that_could_end_the_heredoc_is_refused(value: str) -> None:
    """The rest of it would run as commands."""
    with pytest.raises(UnsafeSpotError):
        filled("cat <<'EOF'\nZzfake\nEOF", value)
