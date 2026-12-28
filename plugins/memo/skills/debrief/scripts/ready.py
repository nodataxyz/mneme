"""The list /delegate starts from, printed as it is: what dixie can do now, in the focus
projects, a repository, an owner's or every project.

First what the user did that no session has acted on yet: their answers, the items they
ticked. Then the projects in the focus list's order: each ready task (open, not the
user's, waiting on no condition), numbered across the list, under its goal; then, on one
line each, what is not ready: what waits on the user, how many tasks wait on something
else.
"""

from layout import PHONE_WIDTH, wrap
from projects import Project, Projects

ALL = "all"


class UnknownScope(ValueError):
    """No such project or owner, or several."""


def select_projects(projects: Projects, scope: str | None) -> tuple[str, list[Project]]:
    """(the scope in words, its projects in order): the focus projects by default."""
    if scope is None:
        name = "focus projects" if projects.focus is not None else "every project"
        return name, projects.in_focus
    in_order = projects.in_order
    if scope == ALL:
        return "every project", in_order
    if scope in projects.stores:
        return f"{scope}'s projects", [p for p in in_order if p.owner == scope]
    named = [project for project in in_order if scope in (project.name, project.label)]
    if len(named) == 1:
        return named[0].label, named
    if named:
        labels = ", ".join(project.label for project in named)
        raise UnknownScope(f"several projects are named {scope}: {labels}")
    raise UnknownScope(f"no project nor owner named {scope}")


def render_to_act_on(projects: list[Project]) -> list[str]:
    """The user's answers and ticked items, still in their TODO.md."""
    lines = []
    for project in projects:
        for item in project.todo.items:
            if item.is_ticked:
                said = f"{item.name} (ticked)"
            elif item.is_answered():
                said = f"{item.name} → {item.answer}"
            else:
                continue
            lines += wrap(f"{project.name}: {said}", PHONE_WIDTH, " · ", "   ")
    return ["YOU ANSWERED, NOT ACTED ON YET", *lines, ""] if lines else []


def render_project(project: Project, first: int) -> list[str]:
    """Its ready tasks by goal, numbered from first, then what is not ready."""
    lines = [project.label]
    if project.todo_problem:
        return lines + wrap(project.todo_problem, PHONE_WIDTH, "  ", "  ")
    opened = project.todo.open_items()
    goal = ""
    for number, item in enumerate((i for i in opened if i.is_ready()), first):
        if item.goal != goal:  # those of no goal come first in the file
            goal = item.goal
            lines += wrap(goal, PHONE_WIDTH, "  ", "  ")
        due = f" (due {item.due_day})" if item.due_day else ""
        lines += wrap(f"{item.name}{due}", PHONE_WIDTH, f" {number:>3}. ", "      ")
    on_user = [item.name for item in opened if item.is_on_user()]
    if on_user:
        text = f"waits on you: {'; '.join(on_user)}"
        lines += wrap(text, PHONE_WIDTH, "  ")
    waiting = sum(not item.is_asked() and item.is_conditional() for item in opened)
    if waiting:
        lines.append(f"  waits on something else: {name_tasks(waiting)}")
    return lines if len(lines) > 1 else [*lines, "  Nothing open."]


def name_tasks(count: int) -> str:
    """ "1 task", "2 tasks"."""
    return f"{count} task{'' if count == 1 else 's'}"


def render_ready(projects: Projects, scope: str | None) -> list[str]:
    """The whole list; UnknownScope for a scope naming no project."""
    name, selected = select_projects(projects, scope)
    count = sum(project.count_ready() for project in selected)
    lines = [f"Ready for dixie · {name} · {name_tasks(count)}", ""]
    lines += render_to_act_on(selected)
    first = 1
    for project in selected:
        lines += [*render_project(project, first), ""]
        first += project.count_ready()
    for note in projects.notes:
        lines += wrap(f"! {note}", PHONE_WIDTH)
    return lines if lines[-1] else lines[:-1]
