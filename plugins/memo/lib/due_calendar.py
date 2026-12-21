"""The due-date calendar: one iCalendar file (RFC 5545) of every open goal and task due
on a day, across the projects /debrief finds, to see deadlines in a calendar.

- Projects: the notebooks of DEBRIEF_OWNERS' owners (memo's places), each its managed
  TODO.md.
- Events: one all-day event per goal or task due on a day (`due YYYY-MM-DD`); one due
  in a month only (`due YYYY-MM`), ticked or answered is left out. SUMMARY
  `[<owner>/<name>] <text>`, prefixed `#<n> ` with the project's rank in the focus
  list; DESCRIPTION the TODO.md's path.
- UID: unique in the file, unchanged while its item is: the project, goal or task,
  its name or text without its date, its day, and which of its TODO.md's identical
  events it is (one gone renumbers its later copies: they look alike). A changed date
  or text gives a new one: meant to be subscribed to, a calendar replacing its events
  at each refresh; imported again, it keeps the former date's event too.
- The file: ~/.local/share/mneme/due.ics by default, mode 600, written whole; local,
  never synced or published. memo's edit hook rewrites it after every edit of a
  TODO.md or the focus list.

Usage: due_calendar.py [file]   (todo.sh ics [file])
Exit codes: 0 written, 3 not set up (DEBRIEF_OWNERS unset), 64 usage.
"""

import hashlib
import os
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from atomic import write_atomically
from focus import read_focus
from places import find_owner
from todo_format import TODO_FILE, parse, parse_due_day

CALENDAR_FILE = ".local/share/mneme/due.ics"  # under home
OWNERS_SETTING = "DEBRIEF_OWNERS"  # debrief's: the owners whose projects are read
LINE_OCTETS = 75  # RFC 5545 3.1: longer content lines are folded
PRODUCT = "-//mneme//due dates//EN"
NOT_SET_UP = 3  # not 2: python3's own, for a script it cannot open
USAGE = 64


@dataclass(frozen=True)
class Due:
    """A goal or task due on a day, in a project."""

    project: str  # <owner>/<name>
    kind: str  # "goal" or "task"
    text: str  # without its due date
    day: date
    twin: int  # 1, then 2... for another of the same kind, text and day in its TODO.md
    todo_file: Path

    def uid(self) -> str:
        """Unique in the file: the project, kind, text, day and twin."""
        key = "\n".join(
            (self.project, self.kind, self.text, str(self.day), str(self.twin))
        )
        return f"{hashlib.sha256(key.encode()).hexdigest()[:32]}@mneme"


def read_dues(project: str, todo_file: Path) -> list[Due]:
    """A managed TODO.md's open goals and tasks due on a day; none for any other file."""
    try:
        parsed = parse(todo_file.read_text(encoding="utf-8"))  # unmanaged: empty
    except (OSError, UnicodeDecodeError):
        return []
    found = [("goal", goal.name, goal.day) for goal in parsed.goals if goal.day]
    for item in parsed.open_items():
        text, day = parse_due_day(item.title)
        if day and not item.is_answered():
            found.append(("task", text, day))
    seen: Counter[tuple[str, str, date]] = Counter()
    dues = []
    for kind, text, day in found:
        seen[kind, text, day] += 1
        dues.append(Due(project, kind, text, day, seen[kind, text, day], todo_file))
    return dues


def find_todo_files(owners: list[str]) -> dict[str, Path]:
    """Each project's TODO.md, by <owner>/<name>."""
    return {
        f"{owner}/{name}": notebook.path / TODO_FILE
        for owner in owners
        for name, notebook in find_owner(owner).notebooks.items()
    }


def read_ranks(projects: set[str]) -> dict[str, int]:
    """Each project's rank among the focus list's projects, as /debrief orders them."""
    try:
        focus = read_focus() or []
    except (OSError, UnicodeDecodeError):
        focus = []  # not read: no rank
    ranks: dict[str, int] = {}
    for label in focus:  # a line naming no project, or one twice, is no rank
        if label in projects:
            ranks.setdefault(label, len(ranks) + 1)
    return ranks


def escape_text(text: str) -> str:
    """A TEXT value (RFC 5545 3.3.11): backslash, semicolon, comma, newline escaped;
    other control characters, which it forbids (a tab aside), dropped."""
    for raw, escaped in (("\\", "\\\\"), (";", "\\;"), (",", "\\,"), ("\n", "\\n")):
        text = text.replace(raw, escaped)
    return "".join(c for c in text if c == "\t" or not (c < " " or c == "\x7f"))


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


def main(arguments: list[str]) -> int:
    """Write the calendar to [file], by default ~/.local/share/mneme/due.ics."""
    if len(arguments) > 1 or (arguments and arguments[0].startswith("-")):
        print("usage: todo.sh ics [file]", file=sys.stderr)
        return USAGE
    owners = list(dict.fromkeys(os.environ.get(OWNERS_SETTING, "").split()))
    if not owners:
        print(f"not set up: {OWNERS_SETTING} is not set", file=sys.stderr)
        return NOT_SET_UP
    path = Path(arguments[0]) if arguments else Path.home() / CALENDAR_FILE
    todo_files = find_todo_files(owners)
    dues = sorted(
        (
            due
            for project, todo in todo_files.items()
            for due in read_dues(project, todo)
        ),
        key=lambda due: (due.day, due.project, due.text),
    )
    ranks = read_ranks(set(todo_files))
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_atomically(path, render(dues, ranks, datetime.now(UTC)))
    print(f"{path}: {len(dues)} due date(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
