#!/usr/bin/env python3
"""The TODO.md format managed by /todo (its SKILL.md, Format), read in one place: by
`todo.sh check` (this file run as a script) and by debrief (imported).

A managed file: the marker, then "# TODO", then the tasks of no goal, then one
"## <goal>" heading per goal (its note link and due date, if any, part of it) with its
tasks. A task: "- [ ] <text>" open or "- [x] <text>" ticked, its detail on the lines
below indented by two spaces. One starting "? " (a question) or "! " (an action) waits
on the user until they answer it: " → <answer>" right after the end of its text (a
period, question or exclamation mark, or a due date) on its last line; an arrow inside
the text ("Settings → Users") is no answer. A deadline: "due YYYY-MM-DD", or
"due YYYY-MM" (from the month's first day), ending a goal's heading or a task's line.
Dates are listed, never errors: a date going by is no format error.

Usage: todo_format.py init <file>     create it: the marker and the title, no task
       todo_format.py check <file>    its format errors, then the items to act on
Exit codes: 0 ok, 1 format errors, 2 file missing, not managed or already there.
"""

import re
import sys
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

MARKER = "<!-- managed by /todo -->"
TITLE = "# TODO"
TODO_FILE = "TODO.md"  # a notebook's
OPEN, TICKED = "- [ ] ", "- [x] "
DETAIL_INDENT = "  "
USER_PREFIXES = ("? ", "! ")  # a question, an action: on the user
# No heading gathers the tasks of no goal: they stand above the goals (an "Upkeep"
# heading was that, before 2026-12-17).
NO_GOAL_HEADING = "Upkeep"
GOAL_HEADING = re.compile(r"## (\S(?:.*\S)?)")
# A goal's note link, after its name in its heading: " · [[<note>]]".
GOAL_NOTE = re.compile(r" · \[\[.*\]\]")
# A due date ending a goal's heading or an item's line, before an optional final
# period and, on a question or action, the user's answer.
DUE = re.compile(r"(?:^|\s)due\s+(\d{4}-\d{2})(-\d{2})?\.?\s*(?:→.*)?$")
# The end of an item's text: its final punctuation, or its due date.
ITEM_END = r"([.?!]|(?:^|\s)due\s+\d{4}-\d{2}(?:-\d{2})?)"
ANSWER = re.compile(ITEM_END + r"\s+→\s+\S")
ANSWERABLE = re.compile(ITEM_END + r"\s*$")
# check's messages for the format errors that need explaining.
UNANSWERABLE = (
    'a question or action ends with ".", "?", "!" or a due date: an answer after'
    " anything else is not read"
)
NO_GOAL_HEADING_USED = (
    f'no "{NO_GOAL_HEADING}" heading: tasks of no goal go above the first goal'
)
UNEXPECTED_LINE = (
    'expected "## <goal>", "- [ ] <item>", indented detail or a blank line'
)


@dataclass(frozen=True)
class Item:
    """One task: open or ticked, under its goal's heading ("" for none)."""

    goal: str
    title: str  # its own line after "- [ ] "
    text: str  # the title, its detail lines folded in
    line: int
    last_line: str  # its last line in the file: the title's, or a detail line's
    is_ticked: bool = False

    def is_answered(self) -> bool:
        """The user wrote an answer after its text: it waits on Claude."""
        return bool(ANSWER.search(self.last_line))

    def is_on_user(self) -> bool:
        """An open question or action, unanswered: it waits on the user."""
        return (
            not self.is_ticked
            and self.title.startswith(USER_PREFIXES)
            and not self.is_answered()
        )


@dataclass
class TodoFile:
    """A managed TODO.md as read: its goals' headings, its items, its format errors."""

    headings: list[tuple[int, str]] = field(default_factory=list)  # (line, heading)
    items: list[Item] = field(default_factory=list)
    errors: list[tuple[int, str]] = field(default_factory=list)  # (line, message)

    def goals(self) -> list[str]:
        """The goals' headings, in order."""
        return [heading for _, heading in self.headings]

    def open_items(self) -> list[Item]:
        """The items not ticked, in order."""
        return [item for item in self.items if not item.is_ticked]


def parse_due(text: str) -> tuple[str, date | None]:
    """(text without its due date and final period, the date); a month is its 1st;
    a date not on the calendar is none (check reports it)."""
    match = DUE.search(text)
    if not match:
        return text.rstrip(" ."), None
    try:
        day = date.fromisoformat(match[1] + (match[2] or "-01"))
    except ValueError:
        return text.rstrip(" ."), None
    return text[: match.start()].rstrip(" ."), day


def parse_goal(heading: str) -> tuple[str, date | None]:
    """A goal's (name, due date): its heading without its note link and date."""
    return parse_due(GOAL_NOTE.sub("", heading, count=1))


def strip_goal_title(heading: str) -> str:
    """A goal's name: its heading without its note link and due date."""
    return parse_goal(heading)[0]


def strip_answer(title: str) -> str:
    """An item's line without the user's answer after its text, if any."""
    match = ANSWER.search(title)
    return title[: match.end(1)] if match else title


def is_managed(text: str) -> bool:
    """Whether the text's first line is the marker."""
    return text.partition("\n")[0] == MARKER


def check_date(text: str, line: int, errors: list[tuple[int, str]]) -> None:
    """Reports a due date not on the calendar."""
    match = DUE.search(text)
    if match and parse_due(text)[1] is None:
        errors.append((line, f"not a date: due {match[1]}{match[2] or ''}"))


def parse(text: str) -> TodoFile:
    """A managed TODO.md's goals, items and format errors; empty for any other text."""
    if not is_managed(text):
        return TodoFile()
    parsed = TodoFile()
    errors = parsed.errors
    lines = text.splitlines()
    if (lines[1] if len(lines) > 1 else "") != TITLE:
        errors.append((2, f'second line must be "{TITLE}"'))
    goal, goal_lines = "", {}
    item: Item | None = None  # the last item: its detail lines follow it

    def end_item() -> None:
        """Reports an open question or action its answer could not follow."""
        is_asked = item and not item.is_ticked and item.title.startswith(USER_PREFIXES)
        if is_asked and not (
            ANSWER.search(item.last_line) or ANSWERABLE.search(item.last_line)
        ):
            errors.append((item.line, UNANSWERABLE))

    for number, line in enumerate(lines[2:], 3):
        if not line:
            continue
        if line.startswith("## "):
            end_item()
            item = None
            match = GOAL_HEADING.fullmatch(line)
            if not match:
                errors.append((number, 'expected "## <goal>"'))
                continue
            goal = match[1]
            if goal == NO_GOAL_HEADING:
                errors.append((number, NO_GOAL_HEADING_USED))
            if goal in goal_lines:
                errors.append((number, f"goal already on line {goal_lines[goal]}"))
            goal_lines[goal] = number
            parsed.headings.append((number, goal))
            check_date(GOAL_NOTE.sub("", goal, count=1), number, errors)
        elif line.startswith((OPEN, TICKED)):
            end_item()
            title = line[len(OPEN) :]
            is_ticked = line.startswith(TICKED)
            if not is_ticked:
                check_date(title, number, errors)
            item = Item(goal, title, title, number, line, is_ticked)
            parsed.items.append(item)
        elif line.startswith(DETAIL_INDENT):
            if item is None:
                errors.append((number, "indented detail without an item above it"))
            elif line.strip():
                detail = line.strip()
                item = replace(item, text=f"{item.text} {detail}", last_line=line)
                parsed.items[-1] = item
        else:
            errors.append((number, UNEXPECTED_LINE))
    end_item()
    return parsed


def read_todo(todo_file: Path) -> TodoFile:
    """A TODO.md's goals, items and errors; empty when not managed."""
    return parse(todo_file.read_text(encoding="utf-8"))


def is_past_due(text: str, today: date) -> bool:
    """Whether text's due date is before today."""
    due = parse_due(text)[1]
    return due is not None and due < today


def check(path: str, today: date) -> int:
    """todo.sh check: prints each format error, then the ticked, answered and past-due
    items and goals; returns the exit code."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"{path}: not found. Create it: /todo init", file=sys.stderr)
        return 2
    if not is_managed(text):
        print(
            f"{path}: not managed by /todo (no marker). Convert it: /todo convert",
            file=sys.stderr,
        )
        return 2
    parsed = parse(text)
    for line, message in parsed.errors:
        print(f"{path}:{line}: {message}")
    asked = [
        item for item in parsed.open_items() if item.title.startswith(USER_PREFIXES)
    ]
    lists = {
        "Ticked, to act on and delete:": [i for i in parsed.items if i.is_ticked],
        "Answered, to act on and delete:": [i for i in asked if i.is_answered()],
        "Past due:": [
            item for item in parsed.open_items() if is_past_due(item.title, today)
        ],
    }
    for heading, items in lists.items():
        if items:
            print(
                heading, *(f"  {item.line}: {item.title}" for item in items), sep="\n"
            )
    goals = [
        (line, goal)
        for line, goal in parsed.headings
        if is_past_due(GOAL_NOTE.sub("", goal, count=1), today)
    ]
    if goals:
        print(
            "Goals past due:", *(f"  {line}: {goal}" for line, goal in goals), sep="\n"
        )
    if parsed.errors:
        print(f"{len(parsed.errors)} format error(s)")
        return 1
    print(f"{path}: ok")
    return 0


def init(path: str) -> int:
    """todo.sh init: creates the file, the marker and the title; refuses an existing
    one; returns the exit code."""
    try:
        with Path(path).open("x", encoding="utf-8") as created:
            created.write(f"{MARKER}\n{TITLE}\n")
    except FileExistsError:
        if is_managed(Path(path).read_text(encoding="utf-8")):
            print(f"{path}: already exists and is managed by /todo", file=sys.stderr)
        else:
            print(
                f"{path}: exists but is not managed by /todo. Convert it: /todo convert",
                file=sys.stderr,
            )
        return 2
    print(f"{path}: created")
    return 0


def main(arguments: list[str]) -> int:
    """todo_format.py init|check <file>."""
    if len(arguments) != 2 or arguments[0] not in ("init", "check"):
        print("usage: todo_format.py init|check <file>", file=sys.stderr)
        return 64
    if arguments[0] == "init":
        return init(arguments[1])
    return check(arguments[1], date.today())


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
