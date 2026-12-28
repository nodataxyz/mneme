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
- A focus project: a line per goal, its state the first that applies (describe_goal);
  without goals, what waits on the user there, else its first task's state.
- In all: dixie's ready tasks in the focus projects (/delegate's), everything waiting on
  the user (/triage's), what is at risk.
"""

from dataclasses import dataclass, field
from datetime import date, datetime

import lib_path  # noqa: F401 - memo's lib/ on the path, for todo_format
from layout import LAPTOP_WIDTH, PHONE_WIDTH, format_day, wrap, wrap_named
from milestones import Milestone
from projects import Project, Projects
from todo_format import Goal, Item
from waiting import Waiting, count_items, fold_dependabot, rank_projects

NAME_WIDTH = 16  # a goal's name in its column; a longer one stands on its own line
RISKS_SHOWN = 5  # the rest are counted
ABOVE = "the step above"  # what Next already says
AT_LAPTOP = " (laptop)"


@dataclass(frozen=True)
class Entry:
    """An open item, where it stands."""

    project: Project
    item: Item
    goal: Goal | None
    milestone: Milestone | None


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
            entries.append(Entry(project, item, goal, next(held, None)))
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
        self.step: Entry | None = None  # the item in Next: said nowhere else

    def render(self) -> list[str]:
        """Every line, a blank one between sections."""
        place = "at the laptop" if self.is_at_laptop else "on the phone"
        day = f"{self.now:%a} {self.now.day} {self.now:%b}"
        sections = [
            [f"Debrief · {day} · {place}"],
            self.render_next(),  # first: it sets the step the others leave out
            *(self.render_milestone(each) for each in self.sources.milestones),
            *(self.render_project(each) for each in self.sources.projects.focus or []),
            self.render_in_all(),
        ]
        return [line for section in sections for line in [*section, ""]][:-1]

    def name_item(self, item: Item) -> str:
        """Its title, said to be the laptop's when read elsewhere."""
        is_marked = item.is_at_laptop() and not self.is_at_laptop
        return item.name + (AT_LAPTOP if is_marked else "")

    def render_step(self, entry: Entry, lead: str = "") -> list[str]:
        """An item as the step to take: its title, why, its project."""
        self.step = entry
        lines = wrap(f"{lead}{entry.item.name}", self.width, " ", " ")
        if entry.item.detail:
            lines += wrap(entry.item.detail, self.width, "   ", "   ")
        return [*lines, *wrap(entry.project.label, self.width, "   ")]

    def render_next(self) -> list[str]:
        """The one step to take now."""
        if self.sources.stopped_sessions:
            names = ", ".join(self.sources.stopped_sessions)
            return ["NEXT", *wrap(f"Answer the prompt of: {names}", self.width, " ")]
        on_user = [entry for entry in self.entries if entry.item.is_on_user()]
        rank = rank_projects([p.label for p in self.sources.projects.focus or []])
        # Stable: a project's own order kept, its goals' items first.
        on_user.sort(key=lambda e: (rank(e.project.label), e.goal is None))
        actions = [entry for entry in on_user if entry.item.is_action()]
        here = [e for e in actions if self.is_at_laptop or not e.item.is_at_laptop()]
        pull_requests = self.list_pull_requests()
        labels = {p.label.lower(): p.label for p in self.sources.projects.every}
        pull_requests.sort(key=lambda pr: rank(labels.get(pr[0].lower(), pr[0])))
        if pull_requests:
            repository, text, link = pull_requests[0]
            label = labels.get(repository.lower(), repository)
            if not here or rank(label) < rank(here[0].project.label):
                return [
                    "NEXT",
                    *wrap(text, self.width, " ", " "),
                    *wrap(link, self.width, "   "),
                ]
        if here:
            return ["NEXT", *self.render_step(here[0])]
        questions = [entry for entry in on_user if not entry.item.is_action()]
        if questions:
            return ["NEXT", *self.render_step(questions[0])]
        if actions:
            lead = "At the laptop, first: "
            nothing = " Nothing from here holds up work."
            return ["NEXT", nothing, *self.render_step(actions[0], lead)]
        return ["NEXT", " Nothing waits on you."]

    def list_pull_requests(self) -> list[tuple[str, str, str]]:
        """Those waiting on the user: (repository, what to do, link)."""
        return [
            (item.repository, f"Your {group.waits_for}: {item.text}", item.link)
            for group in self.sources.waiting.pull_requests
            for item in fold_dependabot(group.items)
        ]

    def render_milestone(self, milestone: Milestone) -> list[str]:
        """Its name and day, dixie's next step, what waits on the user for it."""
        day = format_day(milestone.day, self.today)
        lines = wrap(f"MILESTONE · {milestone.name} · {day}", self.width)
        entries = [e for e in self.entries if e.milestone == milestone]
        if not entries:
            return [*lines, " No open task is due that day."]
        ready = [entry.item for entry in entries if entry.item.is_ready()]
        ready.sort(key=lambda item: not item.next_step)
        step = (ready[0].next_step or ready[0].name) if ready else "nothing ready"
        lines += wrap(f"Next for dixie: {step}", self.width, " ")
        waits = [entry for entry in entries if entry.item.is_on_user()]
        others = [entry for entry in waits if entry is not self.step]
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

    def describe_task(self, entries: list[Entry]) -> str:
        """What dixie does next among entries, "" for nothing: a task with a next step
        before the others, an answer to act on last."""
        tasks = [entry for entry in entries if not entry.item.is_asked()]
        tasks.sort(key=lambda entry: not entry.item.next_step)
        if not tasks:
            is_answered = any(entry.item.is_answered() for entry in entries)
            return "dixie can go on" if is_answered else ""
        first = tasks[0]
        if first.milestone:
            return f"in {first.milestone.name}"
        if first.item.next_step:
            return f"next: {first.item.next_step}"
        if first.item.is_conditional():
            return f"next: {first.item.name}"
        return "dixie can go on"

    def describe_wait(self, entry: Entry) -> str:
        """An item on the user: "waits on you: <what>", or where it is said."""
        if entry is self.step:
            return f"waits on you: {ABOVE}"
        if entry.milestone:
            return f"in {entry.milestone.name}"
        return f"waits on you: {self.name_item(entry.item)}"

    def describe_goal(self, goal: Goal, entries: list[Entry]) -> str:
        """A goal's state: on the user for its first action; else what dixie does next;
        else on the user for a question. Then its due date, but a milestone's."""
        waits = [entry for entry in entries if entry.item.is_on_user()]
        actions = [entry for entry in waits if entry.item.is_action()]
        if actions:
            state = self.describe_wait(actions[0])
        else:
            state = self.describe_task(entries)
            if not state:
                state = self.describe_wait(waits[0]) if waits else "every task is done"
        is_milestone_day = any(goal.day == m.day for m in self.sources.milestones)
        if goal.due and not is_milestone_day:
            state += f", due {format_day(goal.due, self.today)}"
        return state

    def describe_without_goals(self, entries: list[Entry]) -> str:
        """A project without goals: what waits on the user there, actions first; else
        what dixie does next."""
        waits = [entry for entry in entries if entry.item.is_on_user()]
        waits.sort(key=lambda entry: not entry.item.is_action())
        others = [e for e in waits if e is not self.step and not e.milestone]
        if others:
            first = others[0]
            state = f"Waits on you: {self.name_item(first.item)}"
            detail = first.item.detail.rstrip(".,;:")
            state += f"; {detail}" if detail else ""
            state += ". More: /triage" if len(others) > 1 else ""
        elif waits:
            state = self.describe_wait(waits[0])
        else:
            state = self.describe_task(entries) or "nothing open"
        state = state if state.startswith("dixie") else state[0].upper() + state[1:]
        return f"No goals. {state}."

    def render_project(self, project: Project) -> list[str]:
        """A focus project: a line per goal, or that it has none."""
        same_name = [
            other
            for other in self.sources.projects.focus or []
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
            state = self.describe_goal(goal, own)
            lines += wrap_named(goal.name, state, self.width, NAME_WIDTH)
        without = sum(1 for entry in entries if entry.goal is None)
        if without:
            share = "Most" if without * 2 > len(entries) else "Some"
            lines.append(f"  {share} tasks are under no goal.")
        return lines

    def render_in_all(self) -> list[str]:
        """The scope, in numbers, then what is at risk and what was not read."""
        ready = sum(p.count_ready() for p in self.sources.projects.in_focus)
        waiting, at_laptop = count_items(self.sources.waiting)
        lines = [
            "IN ALL",
            f"  dixie can go on  {ready:>3} tasks   /delegate",
            f"  waiting on you   {waiting:>3}         /triage",
        ]
        if not self.is_at_laptop:
            lines.append(f"    from here      {waiting - at_laptop:>3}")
        lines.append(f"    at the laptop  {at_laptop:>3}")
        past = [
            f"{m.name}: its day, {format_day(m.day, self.today)}, is past."
            for m in self.sources.milestones
            if m.day < self.today
        ]
        risks = past + self.sources.risks
        more = len(risks) - RISKS_SHOWN
        shown = risks[:RISKS_SHOWN] + ([f"and {more} more"] if more > 0 else [])
        column = " " * 11
        lines += wrap((shown or ["nothing"])[0], self.width, "  at risk  ", column)
        for risk in shown[1:]:
            lines += wrap(risk, self.width, column, column)
        for note in dict.fromkeys(self.sources.notes):
            lines += wrap(f"! {note}", self.width, "  ")
        return lines
