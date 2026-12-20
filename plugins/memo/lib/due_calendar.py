"""The due-date calendar: one iCalendar file (RFC 5545) of every open goal and task with
a due day, across the projects /debrief finds, to see deadlines in a calendar.

- Projects: the notebooks of DEBRIEF_OWNERS' owners (memo's places), each its managed
  TODO.md.
- Events: one all-day event per goal or task due on a day (`due YYYY-MM-DD`); one due
  in a month only (`due YYYY-MM`), ticked or answered is left out. SUMMARY
  `[<owner>/<name>] <text>`, prefixed `#<n> ` with the project's rank in the focus
  list; DESCRIPTION the TODO.md's path.
- UID: the project, goal or task, and its text without its date: a new date updates
  the event, a renamed item is a new one.
- The file: ~/.local/share/mneme/due.ics by default, mode 600, rewritten whole (a
  temporary file renamed over it); never synced. memo's edit hook rewrites it after
  every edit of a TODO.md or the focus list.

Usage: due_calendar.py [file]   (todo.sh ics [file])
Exit codes: 0 written, 2 not set up (DEBRIEF_OWNERS unset), 64 usage.
"""

import hashlib
import os
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from focus import read_focus
from places import find_owner
from todo_format import DUE, TODO_FILE, is_managed, parse, parse_due

CALENDAR_FILE = ".local/share/mneme/due.ics"  # under home
OWNERS_SETTING = "DEBRIEF_OWNERS"  # debrief's: the owners whose projects are read
LINE_OCTETS = 75  # RFC 5545 3.1: longer content lines are folded
PRODUCT = "-//mneme//due dates//EN"
NOT_SET_UP = 2
USAGE = 64


@dataclass(frozen=True)
class Due:
    """A goal or task due on a day, in a project."""

    project: str  # <owner>/<name>
    kind: str  # "goal" or "task"
    text: str  # without its due date
    day: date
    todo_file: Path

    def uid(self) -> str:
        """Stable across a new date: the project, the kind and the text."""
        key = f"{self.project}\n{self.kind}\n{self.text}".encode()
        return f"{hashlib.sha256(key).hexdigest()[:32]}@mneme"


def due_day(text: str) -> date | None:
    """The day a text is due, when its date names one (`due YYYY-MM-DD`)."""
    match = DUE.search(text)
    return parse_due(text)[1] if match and match[2] else None


def read_dues(project: str, todo_file: Path) -> list[Due]:
    """A managed TODO.md's open goals and tasks due on a day; none for any other file."""
    try:
        text = todo_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    if not is_managed(text):
        return []
    parsed = parse(text)
    dues = [
        Due(project, "goal", goal.name, day, todo_file)
        for goal in parsed.goals
        if (day := due_day(goal.heading))
    ]
    dues += [
        Due(project, "task", parse_due(item.title)[0], day, todo_file)
        for item in parsed.open_items()
        if not item.is_answered() and (day := due_day(item.title))
    ]
    return dues


def collect_dues(owners: list[str]) -> list[Due]:
    """Every project's dues, by day, then project and text; one per UID."""
    dues = [
        due
        for owner in owners
        for name, notebook in find_owner(owner).notebooks.items()
        for due in read_dues(f"{owner}/{name}", notebook.path / TODO_FILE)
    ]
    unique = {due.uid(): due for due in reversed(dues)}  # the first of a UID kept
    return sorted(unique.values(), key=lambda due: (due.day, due.project, due.text))


def escape_text(text: str) -> str:
    """A TEXT value (RFC 5545 3.3.11): backslash, semicolon, comma, newline escaped."""
    for raw, escaped in (("\\", "\\\\"), (";", "\\;"), (",", "\\,"), ("\n", "\\n")):
        text = text.replace(raw, escaped)
    return text


def fold(line: str) -> bytes:
    """A content line in UTF-8, folded at LINE_OCTETS (RFC 5545 3.1): each next part
    starts with a space; a character is never split."""
    data = line.encode()
    parts: list[bytes] = []
    limit = LINE_OCTETS
    while len(data) > limit:
        cut = limit
        while data[cut] & 0xC0 == 0x80:  # a UTF-8 continuation octet: back off
            cut -= 1
        parts.append(data[:cut])
        data = data[cut:]
        limit = LINE_OCTETS - 1  # the leading space counts
    parts.append(data)
    return b"\r\n ".join(parts) + b"\r\n"


def render(dues: list[Due], ranks: dict[str, int], now: datetime) -> bytes:
    """The calendar: one all-day event per due, CRLF lines, folded."""
    stamp = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODUCT}",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:Due dates",
    ]
    for due in dues:
        rank = f"#{ranks[due.project]} " if due.project in ranks else ""
        lines += [
            "BEGIN:VEVENT",
            f"UID:{due.uid()}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{due.day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{due.day + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{escape_text(f'{rank}[{due.project}] {due.text}')}",
            f"DESCRIPTION:{escape_text(str(due.todo_file))}",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return b"".join(fold(line) for line in lines)


def write_calendar(path: Path, content: bytes) -> None:
    """Rewrite the calendar whole, mode 600: a temporary file renamed over it."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(  # created mode 600
        dir=path.parent, prefix=path.name, delete=False
    ) as written:
        temporary = Path(written.name)
        try:
            written.write(content)
            written.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)  # gone once renamed


def main(arguments: list[str]) -> int:
    """Write the calendar to [file], by default ~/.local/share/mneme/due.ics."""
    if len(arguments) > 1 or (arguments and arguments[0].startswith("-")):
        print("usage: todo.sh ics [file]", file=sys.stderr)
        return USAGE
    owners = os.environ.get(OWNERS_SETTING, "").split()
    if not owners:
        print(f"not set up: {OWNERS_SETTING} is not set", file=sys.stderr)
        return NOT_SET_UP
    path = Path(arguments[0]) if arguments else Path.home() / CALENDAR_FILE
    dues = collect_dues(owners)
    ranks = {label: rank for rank, label in enumerate(read_focus() or [], 1)}
    write_calendar(path, render(dues, ranks, datetime.now(UTC)))
    print(f"{path}: {len(dues)} due date(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
