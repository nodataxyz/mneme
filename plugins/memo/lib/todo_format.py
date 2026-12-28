#!/usr/bin/env python3
"""The TODO.md format managed by /todo (stated for Claude in the todo skill's SKILL.md,
Format), written, read and checked in one place: by todo.sh (this file run as a
script) and by debrief (imported). Dates are listed, never errors: a date going by is
no format error.

Usage: todo_format.py init <file>     create it: the marker and the title, no task
       todo_format.py check <file>    its format errors, then the items to act on
Exit codes: 0 ok, 1 format errors, 2 file missing, not read, not managed or already
there.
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
ACTION_PREFIX = "! "
# What stands before a question's or action's own words: its mark, and "@laptop" on an
# action the phone cannot do.
MARK = re.compile(r"^[?!] (?:@laptop\s+)?")
LAPTOP_MARK = re.compile(r"^! @laptop\b")
# A task waiting on a condition starts with one of these (todo's SKILL.md, Format).
CONDITION_PREFIXES = ("Once ", "After ")
# A title's length, its mark, due date and answer left out: past it, check warns.
TITLE_CHARS = 80
# No heading gathers the tasks of no goal: they stand above the goals (an "Upkeep"
# heading was that, before 2026-12-17).
NO_GOAL_HEADING = "Upkeep"
# A goal's note link, after its name in its heading: " · [[<note>]]".
GOAL_NOTE = re.compile(r"\s+·\s+\[\[[^]]*\]\]")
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
# A task's next step, written when a session wraps up with it unfinished: one of its
# detail lines (todo's SKILL.md, Resume).
NEXT_STEP_PREFIX = "Next: "
UNEXPECTED_LINE = (
    'expected "## <goal>", "- [ ] <item>", indented detail or a blank line'
)


@dataclass(frozen=True)
class Goal:
    """One goal: its heading after "## ", its name (no note link, no due date), its due
    date (a month's: its 1st)."""

    line: int
    heading: str
    name: str
    due: date | None
    is_month: bool = False  # its date names a month only

    @property
    def day(self) -> date | None:
        """The day it is due, when its date names one."""
        return None if self.is_month else self.due

    def is_past_due(self, today: date) -> bool:
        """Whether its due date is before today."""
        return self.due is not None and self.due < today


@dataclass(frozen=True)
class Item:
    """One task: open or ticked, under its goal's name ("" for none)."""

    goal: str
    title: str  # its own line after "- [ ] "
    text: str  # the title, its detail lines folded in
    line: int
    last_line: str  # its last line in the file: the title's, or a detail line's
    is_ticked: bool = False
    next_step: str = ""  # its "Next: " detail line's step, if any
    # Its first other detail lines, to the end of a sentence, without the user's answer.
    detail: str = ""

    @property
    def name(self) -> str:
        """Its title as the screens print it: without its mark, its due date, the
        user's answer and a final period."""
        return parse_due(strip_answer(MARK.sub("", self.title)))[0]

    @property
    def answer(self) -> str:
        """The user's answer, "" for none."""
        match = ANSWER.search(self.last_line) if self.is_asked() else None
        return self.last_line[match.end() - 1 :].strip() if match else ""

    @property
    def due(self) -> date | None:
        """Its due date (a month's: its 1st)."""
        return parse_due(self.title)[1]

    @property
    def due_day(self) -> date | None:
        """The day it is due, when its date names one."""
        return parse_due_day(self.title)[1]

    @property
    def due_said(self) -> str:
        """Its due date as its line writes it, a day or a month; "" for none."""
        return (
            str(self.due_day)
            if self.due_day
            else f"{self.due:%Y-%m}"
            if self.due
            else ""
        )

    def is_past_due(self, today: date) -> bool:
        """Whether its due date is before today."""
        return self.due is not None and self.due < today

    def is_action(self) -> bool:
        """An open action, answered or not: only the user can do it."""
        return self.is_asked() and self.title.startswith(ACTION_PREFIX)

    def is_at_laptop(self) -> bool:
        """An action the phone cannot do."""
        return bool(LAPTOP_MARK.search(self.title))

    def is_conditional(self) -> bool:
        """A task waiting on a condition ("Once …", "After …")."""
        return self.title.startswith(CONDITION_PREFIXES)

    def is_ready(self) -> bool:
        """An open task Claude can do now: not the user's, waiting on no condition."""
        return not (self.is_ticked or self.is_asked() or self.is_conditional())

    def has_misplaced_answer(self) -> bool:
        """An answer on its title, not read there: its detail lines follow."""
        return self.is_on_user() and bool(ANSWER.search(self.title))

    def is_answered(self) -> bool:
        """An open question or action the user answered after its text: it waits on
        Claude."""
        return bool(self.answer)

    def is_asked(self) -> bool:
        """An open question or action: on the user until answered."""
        return not self.is_ticked and self.title.startswith(USER_PREFIXES)

    def is_on_user(self) -> bool:
        """An open question or action, unanswered: it waits on the user."""
        return self.is_asked() and not self.answer


@dataclass
class TodoFile:
    """A managed TODO.md as read: its goals, its items, its format errors."""

    goals: list[Goal] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    errors: list[tuple[int, str]] = field(default_factory=list)  # (line, message)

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


def parse_due_day(text: str) -> tuple[str, date | None]:
    """(text without its due date and final period, the day it is due); none for a
    date naming a month only."""
    stripped, day = parse_due(text)
    match = DUE.search(text)
    return stripped, day if match and match[2] else None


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
    # Newlines only, a pasted U+2028 kept in its line (a file read as text has its CRLF
    # made LF already).
    lines = text.split("\n")
    if (lines[1] if len(lines) > 1 else "") != TITLE:
        errors.append((2, f'second line must be "{TITLE}"'))
    goal = ""
    item: Item | None = None  # the last item: its detail lines follow it

    def end_item() -> None:
        """Reports an open question or action its answer could not follow."""
        if (
            item
            and item.is_asked()
            and not (item.is_answered() or ANSWERABLE.search(item.last_line))
        ):
            errors.append((item.line, UNANSWERABLE))

    for number, line in enumerate(lines[2:], 3):
        if not line:
            continue
        if line.startswith("## "):
            end_item()
            item = None
            heading = line[3:].strip()
            # Read all the same, its tasks its own: only its spacing is wrong.
            if line != f"## {heading}" or not heading:
                errors.append((number, 'expected "## <goal>"'))
            without_note = GOAL_NOTE.sub("", heading, count=1)
            check_date(without_note, number, errors)
            goal, due = parse_due(without_note)
            if heading and not goal:
                errors.append((number, "a goal's heading starts with its name"))
            if not goal:
                continue
            if goal == NO_GOAL_HEADING:
                errors.append((number, NO_GOAL_HEADING_USED))
            earlier = [known.line for known in parsed.goals if known.name == goal]
            if earlier:
                errors.append((number, f"goal already on line {earlier[-1]}"))
            is_month = due is not None and parse_due_day(without_note)[1] is None
            parsed.goals.append(Goal(number, heading, goal, due, is_month))
        elif line.startswith((OPEN, TICKED)):
            end_item()
            title = line[len(OPEN) :].strip()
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
                if detail.startswith(NEXT_STEP_PREFIX):
                    if item.next_step:
                        errors.append((number, "a second next step for this task"))
                    step = detail.removeprefix(NEXT_STEP_PREFIX).strip()
                    item = replace(item, next_step=step)
                elif not item.detail.endswith((".", "?", "!")):  # a sentence wrapped
                    sentence = f"{item.detail} {strip_answer(detail)}".strip()
                    item = replace(item, detail=sentence)
                parsed.items[-1] = item
        else:
            errors.append((number, UNEXPECTED_LINE))
    end_item()
    return parsed


def check(path: str, today: date) -> int:
    """todo.sh check: prints each format error, then the items and goals to act on
    (ticked, answered, waiting on a condition though marked, past due) and the long
    titles; returns the exit code."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"{path}: not found. Create it: /todo init", file=sys.stderr)
        return 2
    except (OSError, UnicodeDecodeError) as error:  # a folder, rights, not UTF-8
        print(f"{path}: not read: {error}", file=sys.stderr)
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
    lists = {
        "Ticked, to act on and delete:": [i for i in parsed.items if i.is_ticked],
        "Answered, to act on and delete:": [i for i in parsed.items if i.is_answered()],
        "Answered on its first line, to move to its last:": [
            item for item in parsed.items if item.has_misplaced_answer()
        ],
        "Actions waiting on a condition, to unmark until it is met:": [
            item
            for item in parsed.items
            if item.is_action()
            and item.is_on_user()
            and item.name.startswith(CONDITION_PREFIXES)
        ],
        "Past due:": [item for item in parsed.open_items() if item.is_past_due(today)],
    }
    for heading, items in lists.items():
        if items:
            print(
                heading, *(f"  {item.line}: {item.title}" for item in items), sep="\n"
            )
    past_due = [goal for goal in parsed.goals if goal.is_past_due(today)]
    if past_due:
        print(
            "Goals past due:",
            *(f"  {goal.line}: {goal.heading}" for goal in past_due),
            sep="\n",
        )
    long_titles = [
        str(item.line)
        for item in parsed.open_items()
        if len(item.name) > TITLE_CHARS and not item.is_answered()
    ]
    if long_titles:  # line numbers only: a file may hold dozens
        print(
            f"Titles over {TITLE_CHARS} characters, to shorten, their detail moved"
            f" under them: line(s) {', '.join(long_titles)}"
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
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:  # a folder, rights: not a file of /todo either
            text = ""
        if is_managed(text):
            print(f"{path}: already exists and is managed by /todo", file=sys.stderr)
        else:
            print(
                f"{path}: exists but is not managed by /todo. Convert it: /todo convert",
                file=sys.stderr,
            )
        return 2
    except OSError as error:  # no such folder, rights
        print(f"{path}: not created: {error}", file=sys.stderr)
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
