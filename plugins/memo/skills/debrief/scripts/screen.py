"""/debrief's screen on the machine, printed as it is: Next, the milestones, the focus
projects, In all.

Each fact shows once: the step in Next is not repeated below, a milestone's tasks show
under it only (their goal says "in <milestone>"). States are words; numbers stand in
In all only. Titles are printed as they are (todo's SKILL.md, Format).

- Next, one step: a session stopped at a prompt; else the first action or pull request
  waiting on the user that they can do from where they are, in the focus list's order,
  then the other projects'; else the first question in that order; else nothing, with
  the first action for the laptop. In a project: its goals' items first, its pull
  requests last.
- A milestone (milestones.py): its day, dixie's next step (a task with a `Next:` step
  before the others), what waits on the user for it.
- A focus project: a line per goal, and one for its tasks under none, each with the
  state of the item that speaks for them (Screen.pick); without goals, what waits on the user there, else its first task's state.
- In all: dixie's ready tasks in the focus projects (/delegate's), everything waiting on
  the user (/triage's), what is at risk.
"""

from dataclasses import dataclass, field
from datetime import date, datetime

import lib_path  # noqa: F401 - memo's lib/ on the path, for todo_format
from layout import (
    LAPTOP_WIDTH,
    PHONE_WIDTH,
    format_day,
    format_month,
    wrap,
    wrap_named,
)
from milestones import Milestone
from projects import Project, Projects
from todo_format import Goal, Item
from waiting import Waiting, order_waits

NAME_WIDTH = 16  # a goal's name in its column; a longer one stands on its own line
RISKS_SHOWN = 5  # the rest are counted
STRAYS_SAID = "clones left out: `/debrief detail` lists them."  # after their number
ABOVE = "the step above"  # what Next already says
AT_LAPTOP = " (laptop)"


@dataclass(frozen=True)
class Entry:
    """An open item, where it stands."""

    project: Project
    item: Item
    goal: Goal | None
    milestones: tuple[Milestone, ...]  # those it is a task of, one as a rule

    def describe_step(self) -> str:
        """What dixie does for it: its next step, the user's answer, or the task."""
        if self.item.is_answered():
            return "act on your answer"
        return self.item.next_step or self.item.name


@dataclass
class Sources:
    """What the screen is made of, as read."""

    projects: Projects
    waiting: Waiting
    milestones: list[Milestone] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    stopped_sessions: list[str] = field(default_factory=list)  # at a prompt: names
    notes: list[str] = field(default_factory=list)  # what was not read or not set up


def list_entries(projects: Projects, milestones: list[Milestone]) -> list[Entry]:
    """Every open item of every project, the focus list's first."""
    entries = []
    for project in projects.in_order:
        goals = {goal.name: goal for goal in project.todo.goals}
        for item in project.todo.open_items():
            goal = goals.get(item.goal)
            held = (m for m in milestones if m.holds(project.owner, item, goal))
            entries.append(Entry(project, item, goal, tuple(held)))
    return entries


class Screen:
    """The screen's lines, for where the user reads it."""

    def __init__(self, sources: Sources, now: datetime, is_at_laptop: bool) -> None:
        self.sources = sources
        self.now = now
        self.today: date = now.date()
        self.is_at_laptop = is_at_laptop
        self.width = LAPTOP_WIDTH if is_at_laptop else PHONE_WIDTH
        self.entries = list_entries(sources.projects, sources.milestones)
        order = [project.label for project in sources.projects.in_order]
        self.waits = order_waits(sources.waiting, order)
        self.step: Item | None = None  # the item in Next: said nowhere else

    def render(self) -> list[str]:
        """Every line, a blank one between sections."""
        place = "at the laptop" if self.is_at_laptop else "on the phone"
        day = f"{self.now:%a} {self.now.day} {self.now:%b}"
        sections = [
            [f"Debrief · {day} · {place}"],
            self.render_next(),  # first: it sets the step the others leave out
            *(self.render_milestone(each) for each in self.sources.milestones),
            *(self.render_project(each) for each in self.sources.projects.in_focus),
            self.render_in_all(),
        ]
        return [line for section in sections for line in [*section, ""]][:-1]

    def name_item(self, item: Item) -> str:
        """Its title, said to be the laptop's when read elsewhere."""
        is_marked = item.is_at_laptop() and not self.is_at_laptop
        return item.name + (AT_LAPTOP if is_marked else "")

    def render_step(self, label: str, item: Item, lead: str = "") -> list[str]:
        """An item as the step to take: its title, why, its project."""
        self.step = item
        lines = wrap(f"{lead}{item.name}", self.width, " ", " ")
        if item.detail:
            lines += wrap(item.detail, self.width, "   ", "   ")
        return [*lines, *wrap(label, self.width, "   ")]

    def can_do_here(self, item: Item) -> bool:
        """Whether an action can be done from where the user is."""
        return item.is_action() and (self.is_at_laptop or not item.is_at_laptop())

    def render_next(self) -> list[str]:
        """The one step to take now."""
        if self.sources.stopped_sessions:
            names = ", ".join(self.sources.stopped_sessions)
            return ["NEXT", *wrap(f"Answer the prompt of: {names}", self.width, " ")]
        tasks: list[tuple[str, Item]] = []
        for project in self.waits:
            own = [item.task for item in project.tasks if item.task]
            for task in own:
                if self.can_do_here(task):
                    return ["NEXT", *self.render_step(project.label, task)]
            for waits_for, item in project.pull_requests:
                text = f"Your {waits_for}: {item.text}"
                link = wrap(item.link, self.width, "   ")
                return ["NEXT", *wrap(text, self.width, " ", " "), *link]
            tasks += [(project.label, task) for task in own]
        for label, task in tasks:
            if not task.is_action():
                return ["NEXT", *self.render_step(label, task)]
        for label, task in tasks:  # only the laptop's are left
            step = self.render_step(label, task, "At the laptop, first: ")
            return ["NEXT", " Nothing from here holds up work.", *step]
        if self.sources.notes:  # what waits may be in what was not read
            text = (
                "Nothing found that waits on you; not everything was read, see the end."
            )
            return ["NEXT", *wrap(text, self.width, " ", " ")]
        return ["NEXT", " Nothing waits on you."]

    def render_milestone(self, milestone: Milestone) -> list[str]:
        """Its name and day, dixie's next step, what waits on the user for it."""
        day = format_day(milestone.day, self.today)
        past = ", past" if milestone.day < self.today else ""
        lines = wrap(f"MILESTONE · {milestone.name} · {day}{past}", self.width)
        entries = [e for e in self.entries if milestone in e.milestones]
        if not entries:
            return [*lines, " No open task is due that day."]
        work = [entry for entry in entries if not entry.item.is_on_user()]
        now = [entry for entry in work if not entry.item.is_conditional()]
        step = self.pick(now or work).describe_step() if work else "nothing"
        lines += wrap(f"Next for dixie: {step}", self.width, " ")
        waits = [entry for entry in entries if entry.item.is_on_user()]
        others = [entry for entry in waits if entry.item is not self.step]
        if not waits:
            return [*lines, " Nothing waits on you."]
        if not others:
            return [*lines, f" Waits on you: {ABOVE}."]
        lines.append(" Waits on you:")
        for entry in others:
            lines += wrap(self.name_item(entry.item), self.width, " · ", "   ")
            if entry.item.detail:
                lines += wrap(entry.item.detail, self.width, "     ", "     ")
        return lines

    def is_said(self, entry: Entry) -> bool:
        """Whether an item is shown elsewhere: in Next, or under its milestone."""
        return entry.item is self.step or bool(entry.milestones)

    def pick(self, entries: list[Entry]) -> Entry:
        """The one of several items that speaks for them, the only place that decides
        it: the user's action, else dixie's work, else the user's question; of the
        user's, one not said elsewhere first; of dixie's, a task with a next step, then
        an answer to act on, then the others, one waiting on a condition included. Ties:
        the file's order."""

        def rank(entry: Entry) -> tuple[int, int]:
            item = entry.item
            if item.is_on_user():
                return (0 if item.is_action() else 2, int(self.is_said(entry)))
            return (1, 0 if item.next_step else 1 if item.is_asked() else 2)

        return min(entries, key=rank)

    def describe(self, entry: Entry, with_detail: bool = False) -> str:
        """An item as a state: "waits on you: <what>[; <why>]" ("the step above" for the
        one in Next); "in <milestone>"; "next: <step>" for a next step or a condition;
        else "dixie can go on"."""
        item = entry.item
        if item is self.step:
            return f"waits on you: {ABOVE}"
        if entry.milestones:
            return f"in {entry.milestones[0].name}"
        if item.is_on_user():
            detail = item.detail.rstrip(".,;:") if with_detail else ""
            return (
                f"waits on you: {self.name_item(item)}{f'; {detail}' if detail else ''}"
            )
        if item.next_step or item.is_conditional():
            return f"next: {entry.describe_step()}"
        return "dixie can go on"

    def describe_goal(self, project: Project, goal: Goal, entries: list[Entry]) -> str:
        """A goal's state, then its due date, but a milestone's."""
        state = self.describe(self.pick(entries)) if entries else "every task is done"
        is_held = any(
            milestone.holds_goal(project.owner, goal)
            for milestone in self.sources.milestones
        )
        if goal.due and not is_held:
            is_day = goal.day is not None
            due = format_day(goal.due, self.today) if is_day else format_month(goal.due)
            state += f" (due {due})"
        return state

    def describe_without_goals(self, entries: list[Entry]) -> str:
        """A project without goals: what waits on the user there, actions first, what is
        not said elsewhere first; else what dixie does next."""
        waits = [entry for entry in entries if entry.item.is_on_user()]
        unsaid = [entry for entry in waits if not self.is_said(entry)]
        state = "nothing open"
        if entries:
            picked = self.pick(unsaid or waits or entries)
            state = self.describe(picked, with_detail=True)
        more = " More: /triage." if len(unsaid) > 1 else ""
        end = "" if state.endswith((".", "?", "!")) else "."
        return f"No goals. {state[0].upper()}{state[1:]}{end}{more}"

    def render_project(self, project: Project) -> list[str]:
        """A focus project: a line per goal, or that it has none."""
        same_name = [
            other
            for other in self.sources.projects.in_focus
            if other.name == project.name
        ]
        lines = [project.name if len(same_name) == 1 else project.label]
        if project.todo_problem:
            return lines + wrap(project.todo_problem, self.width, "  ", "  ")
        entries = [entry for entry in self.entries if entry.project is project]
        if not project.todo.goals:
            text = self.describe_without_goals(entries)
            return lines + wrap(text, self.width, "  ", "  ")
        for goal in project.todo.goals:
            own = [entry for entry in entries if entry.item.goal == goal.name]
            state = self.describe_goal(project, goal, own)
            lines += wrap_named(goal.name, state, self.width, NAME_WIDTH)
        without = [entry for entry in entries if entry.goal is None]
        if without:
            state = self.describe(self.pick(without))
            lines += wrap_named("No goal", state, self.width, NAME_WIDTH)
        return lines

    def render_in_all(self) -> list[str]:
        """The scope, in numbers, then what is at risk and what was not read."""
        ready = sum(p.count_ready() for p in self.sources.projects.in_focus)
        waiting = sum(project.count() for project in self.waits)
        at_laptop = sum(
            item.task is not None and item.task.is_at_laptop()
            for project in self.waits
            for item in project.tasks
        )
        lines = [
            "IN ALL",
            f"  dixie can go on  {ready:>3} {'task ' if ready == 1 else 'tasks'}   /delegate",
            f"  waiting on you   {waiting:>3}         /triage",
        ]
        if not self.is_at_laptop:
            lines.append(f"    from here      {waiting - at_laptop:>3}")
        lines.append(f"    at the laptop  {at_laptop:>3}")
        strays = self.sources.projects.strays
        if len(strays) > 1:  # on one line: they never hide the other risks
            strays = [f"{len(strays)} {STRAYS_SAID}"]
        risks = strays + self.sources.risks
        more = len(risks) - RISKS_SHOWN
        shown = risks[:RISKS_SHOWN] + ([f"and {more} more"] if more > 0 else [])
        column = " " * 11
        lines += wrap((shown or ["nothing"])[0], self.width, "  at risk  ", column)
        for risk in shown[1:]:
            lines += wrap(risk, self.width, column, column)
        for note in dict.fromkeys(self.sources.notes):
            lines += wrap(f"! {note}", self.width, "  ")
        return lines
