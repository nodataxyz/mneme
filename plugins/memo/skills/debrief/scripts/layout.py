"""How /debrief's screen and /delegate's list are laid out: plain text, wrapped by the
script to the width of where the user reads it, printed as it is in a code block."""

import textwrap
from datetime import date

PHONE_WIDTH, LAPTOP_WIDTH = 48, 88
MONTHS_SHOWN_WITHOUT_YEAR = 11


def wrap(
    text: str, width: int, indent: str = "", hanging: str | None = None
) -> list[str]:
    """Text wrapped to width, its first line after indent, the others after hanging
    (default: two spaces more); a word too long (a link) is never cut."""
    return textwrap.wrap(
        text,
        width,
        initial_indent=indent,
        subsequent_indent=indent + "  " if hanging is None else hanging,
        break_long_words=False,
        break_on_hyphens=False,
    )


def wrap_named(name: str, text: str, width: int, name_width: int) -> list[str]:
    """ " <name>  <text>" in two columns; a name longer than its column, on its own
    line, the text under it."""
    if len(name) > name_width:
        return [*wrap(name, width, "  ", "  "), *wrap(text, width, "    ", "    ")]
    label = f"  {name:<{name_width}}  "
    return wrap(text, width, label, " " * len(label))


def format_month(day: date) -> str:
    """ "Jan 2027"."""
    return f"{day:%b %Y}"


def format_day(day: date, today: date) -> str:
    """ "31 Jan", its year added when it is not within the year around today."""
    months = abs((day.year - today.year) * 12 + day.month - today.month)
    year = f" {day.year}" if months > MONTHS_SHOWN_WITHOUT_YEAR else ""
    return f"{day.day} {day:%b}{year}"
