"""/debrief's screen on the machine, printed as it is: the milestones, the focus
projects, In all.

An overview: one line per goal, its name cut to one line, and one word for who holds the
next step (name_holder). No item's title nor its why: those are /triage's and /delegate's.

- A milestone (milestones.py): its day, whether dixie can go on, how many items wait on
  the user for it. MARK stands on its line and on each line below that holds some of its
  work.
- A focus project: a line per goal, and one for its tasks under none.
- In all: dixie's ready tasks in the focus projects (/delegate's), everything waiting on
  the user (/triage's), what is at risk, in short (`/debrief detail` says it in full).
- Below, what was not read or not set up; last, the sessions stopped at a prompt.
"""

from dataclasses import dataclass, field
from datetime import datetime

import lib_path  # noqa: F401 - memo's lib/ on the path, for todo_format
from layout import PHONE_WIDTH, cut, format_day, wrap
from milestones import Milestone
from projects import Project, Projects
from ready import name_tasks
from todo_format import Item
from waiting import Waiting, order_waits

MARK = "◆"  # a milestone's, and its goals'
NAME_WIDTH = 34  # a goal's name in its column, cut to it
NO_GOAL = "no goal"
IN_ALL = "IN ALL  "
# Who holds the next step of a goal.
USER, DIXIE, CONDITION, NOBODY = "you", "dixie", "waiting", "done"


@dataclass
class Sources:
    """What the screen is made of, as read."""

    projects: Projects
    waiting: Waiting | None  # None: not read
    milestones: list[Milestone] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)  # in short
    notes: list[str] = field(default_factory=list)  # what was not read or not set up
    stopped_sessions: list[str] = field(default_factory=list)  # at a prompt: names


def name_holder(items: list[Item]) -> str:
    """Who holds the next step of a goal's items: dixie while it can go on, else the
    user when one waits on them, else a condition; nobody when there is none."""
    if any(item.is_on_claude() for item in items):
        return DIXIE
    if any(item.is_on_user() for item in items):
        return USER
    return CONDITION if items else NOBODY


def list_milestone_items(milestone: Milestone, project: Project) -> list[Item]:
    """A project's items that are the milestone's."""
    todo = project.todo
    return [
        item
        for item in todo.items
        if milestone.holds(project.owner, item, todo.find_goal(item.goal))
    ]


def render_milestone(
    milestone: Milestone, projects: Projects, now: datetime
) -> list[str]:
    """Its name and day, then beside them whether dixie can go on and how many items
    wait on the user."""
    day = format_day(milestone.day, now.date())
    past = ", past" if milestone.day < now.date() else ""
    head = f"{MARK} {milestone.name} · {day}{past}"
    items = [
        i for each in projects.every for i in list_milestone_items(milestone, each)
    ]
    if not items:
        facts = ["no open task"]
    else:
        waits = sum(item.is_on_user() for item in items)
        facts = [
            "dixie can go on"
            if any(item.is_on_claude() for item in items)
            else "nothing for dixie now",
            f"{waits or 'nothing'} wait{'' if waits > 1 else 's'} on you",
        ]
    column = len(head) + 3
    if column + max(map(len, facts)) > PHONE_WIDTH:  # a long name: the facts under it
        return [*wrap(head, PHONE_WIDTH), *(f"    {fact}" for fact in facts)]
    return [
        f"{head if index == 0 else '':<{column}}{fact}"
        for index, fact in enumerate(facts)
    ]


def render_line(name: str, items: list[Item], is_marked: bool = False) -> str:
    """A goal's line, or no goal's: its name, a milestone's mark, who holds its next step."""
    mark = MARK if is_marked else " "
    return f"  {cut(name, NAME_WIDTH):<{NAME_WIDTH}} {mark}   {name_holder(items)}"


def render_project(project: Project, sources: Sources) -> list[str]:
    """A focus project: a line per goal, then one for its tasks under none."""
    names = [other.name for other in sources.projects.in_focus]
    lines = [project.name if names.count(project.name) == 1 else project.label]
    if project.todo_problem:
        return lines + wrap(project.todo_problem, PHONE_WIDTH, "  ", "  ")
    marked = {  # the goals holding a milestone's work, "" for no goal
        item.goal
        for milestone in sources.milestones
        for item in list_milestone_items(milestone, project)
    }
    for goal in project.todo.goals:
        own = [item for item in project.todo.items if item.goal == goal.name]
        lines.append(render_line(goal.name, own, goal.name in marked))
    without = [item for item in project.todo.items if not item.goal]
    if without:
        lines.append(render_line(NO_GOAL, without, "" in marked))
    return lines if len(lines) > 1 else [*lines, "  nothing open"]


def render_in_all(sources: Sources) -> list[str]:
    """The scope: what dixie can do, what waits on the user, what is at risk."""
    ready = sum(project.count_ready() for project in sources.projects.in_focus)
    waiting = "not read"
    if sources.waiting:
        waits = order_waits(sources.waiting, [])
        waiting = str(sum(project.count() for project in waits))
    strays = len(sources.projects.strays)
    risks = [f"{strays} clone{'' if strays == 1 else 's'} left out"] if strays else []
    risks += sources.risks
    at_risk = ", ".join(dict.fromkeys(risks)) or "nothing"
    column = " " * len(IN_ALL)
    return [
        f"{IN_ALL}dixie can go on: {name_tasks(ready)} (/delegate)",
        f"{column}waiting on you: {waiting} (/triage)",
        *wrap(f"at risk: {at_risk}", PHONE_WIDTH, column),
    ]


def render_screen(sources: Sources, now: datetime) -> list[str]:
    """Every line, a blank one between sections."""
    projects = sources.projects
    stopped = ", ".join(sources.stopped_sessions)
    sections = [
        [f"Debrief · {now:%a} {now.day} {now:%b}"],
        *(render_milestone(each, projects, now) for each in sources.milestones),
        [line for each in projects.in_focus for line in render_project(each, sources)],
        render_in_all(sources),
        [
            line
            for note in dict.fromkeys(sources.notes)
            for line in wrap(f"! {note}", PHONE_WIDTH)
        ],
        wrap(f"stopped at a prompt: {stopped}", PHONE_WIDTH) if stopped else [],
    ]
    return [line for part in sections if part for line in [*part, ""]][:-1]
