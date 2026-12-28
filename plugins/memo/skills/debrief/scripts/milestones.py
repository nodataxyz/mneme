"""The milestones the user set, for /debrief's screen: a reference note (a note at the
root of an owner's store) with a line `milestone: YYYY-MM-DD` among its first lines, as
its `aliases:`. Its name is the note's title. Its tasks carry no link to it: they are
those due that very day in any of the owner's projects, and those of a goal due that day.
"""

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import lib_path  # noqa: F401 - memo's lib/ on the path, for todo_format
from todo_format import Goal, Item

MILESTONE_LINE = re.compile(r"^milestone:\s*(\S+)\s*$", re.IGNORECASE)
TITLE_LINE = re.compile(r"^#\s+(.+?)\s*$")
LINES_READ = 10  # the title and the milestone line sit among a note's first lines


@dataclass(frozen=True)
class Milestone:
    """A day an owner's work aims at."""

    owner: str
    name: str
    day: date

    def holds(self, owner: str, item: Item, goal: Goal | None) -> bool:
        """Whether an owner's item is one of its tasks: due that day, or its goal is."""
        days = (item.due_day, goal.day if goal else None)
        return owner == self.owner and self.day in days


def read_milestone(owner: str, note: Path) -> Milestone | str | None:
    """The milestone a reference note sets; why it cannot be read; None for none."""
    try:
        with note.open(encoding="utf-8") as file:
            lines = [line.strip() for _, line in zip(range(LINES_READ), file)]
    except (OSError, UnicodeDecodeError):
        return None  # a note of any kind: not known to set one
    days = [match[1] for line in lines if (match := MILESTONE_LINE.match(line))]
    if not days:
        return None
    titles = [match[1] for line in lines if (match := TITLE_LINE.match(line))]
    try:
        return Milestone(owner, (titles or [note.stem])[0], date.fromisoformat(days[0]))
    except ValueError:
        return (
            f"{owner}'s note {note.name}: not a date (YYYY-MM-DD): milestone: {days[0]}"
        )


def read_milestones(stores: dict[str, list[Path]]) -> tuple[list[Milestone], list[str]]:
    """Every milestone set in the owners' stores, the nearest first, and what could not
    be read."""
    found = [
        read_milestone(owner, note)
        for owner, folders in stores.items()
        for store in folders
        for note in sorted(store.glob("*.md"))
    ]
    milestones = [each for each in found if isinstance(each, Milestone)]
    return (
        sorted(milestones, key=lambda each: (each.day, each.name)),
        [each for each in found if isinstance(each, str)],
    )
