"""The overview's Changed since you last looked (the machine only).

When the user last looked: the time the overview was last shown, kept in
~/.cache/mneme/last-looked (written after each overview); the first time, a day ago.

What changed since, read-only:
  - per goal, the tasks done (questions and actions included): the open items of a
    project's TODO.md then that are open nowhere in it now, ticked or deleted, both
    as its git history has them (the store's, or the clone's for a clone's own
    notebook: folio-sync commits a store's edits within minutes; an edit not
    committed yet shows once it is, so nothing shows twice). Items are matched by
    their line, the user's answer left out: a task moved to another goal is still
    open, a reworded one is done. A goal whose name is gone is said closed;
  - the pull requests merged in the owners' repositories (gh search).
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from health import run_command
from projects import Project
from waiting import (
    TODO_FILE,
    flag_each,
    goal_names,
    goal_title,
    parse_todo,
    search_pull_requests,
    without_answer,
)

LAST_LOOKED = ".cache/mneme/last-looked"  # under home
FIRST_LOOK = timedelta(days=1)  # how far back the first overview reads
CHANGES_SHOWN = 5  # lines; the rest are counted
TASKS_NAMED = 3  # a goal's done tasks named on its line; the rest are counted
TITLE_CHARS = 60


def read_last_looked(now: datetime) -> datetime:
    """When the overview was last shown; FIRST_LOOK before now the first time."""
    try:
        text = (Path.home() / LAST_LOOKED).read_text(encoding="utf-8").strip()
        return datetime.fromisoformat(text).astimezone()
    except (OSError, ValueError):
        return now - FIRST_LOOK


def record_last_looked(now: datetime) -> None:
    """Keep now as the time the user last looked."""
    path = Path.home() / LAST_LOOKED
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(now.isoformat() + "\n", encoding="utf-8")


def last_commit(path: Path, moment: datetime | None) -> str | None:
    """The last commit of path's repository touching it, at moment (None: now): ""
    when none; None when it is in no repository."""
    before = [f"--before={moment.isoformat()}"] if moment else []
    is_ok, output, _ = run_command(
        ["git", "-C", str(path.parent), "rev-list", "-1", *before, "HEAD"]
        + ["--", path.name]
    )
    return output.strip() if is_ok else None


def read_at(path: Path, commit: str) -> str:
    """The file's text at commit; "" when it is unreadable there."""
    is_ok, output, _ = run_command(
        ["git", "-C", str(path.parent), "show", f"{commit}:./{path.name}"]
    )
    return output if is_ok else ""


def clip(text: str) -> str:
    """The text, cut to TITLE_CHARS with an ellipsis."""
    return text if len(text) <= TITLE_CHARS else text[: TITLE_CHARS - 1] + "…"


def tasks_done(project: Project, since: datetime) -> list[str]:
    """One line per goal with tasks done since, "<project> › <goal>: <n> done:
    <titles>", then one for the tasks of no goal (upkeep, the former format's)."""
    todo_file = project.home / TODO_FILE
    then, now = last_commit(todo_file, since), last_commit(todo_file, None)
    if not then or not now or then == now:
        return []  # in no repository, new since, or unchanged
    old_headings, old_items = parse_todo(read_at(todo_file, then))
    new_headings, new_items = parse_todo(read_at(todo_file, now))
    goals = goal_names(old_headings) or []
    new_goals = {goal_title(heading) for heading in new_headings}
    still_open = {without_answer(item.title) for item in new_items}
    done: dict[str, list[str]] = {}  # by goal, "" for none
    for item in old_items:
        if without_answer(item.title) not in still_open:
            goal = item.section if item.section in goals else ""
            done.setdefault(goal, []).append(item.title)
    lines = []
    for goal in sorted(done, key=lambda goal: not goal):  # the goals' first
        titles = done[goal]
        name = goal_title(goal)
        where = f"{project.label} › {name}" if goal else project.label
        is_closed = goal and name not in new_goals
        named = "; ".join(clip(title) for title in titles[:TASKS_NAMED])
        more = len(titles) - TASKS_NAMED
        lines.append(
            f"- {where}{' (goal closed)' if is_closed else ''}: {len(titles)} done:"
            f" {named}{f' and {more} more' if more > 0 else ''}"
        )
    return lines


def merged_pull_requests(owners: list[str], since: datetime) -> list[str]:
    """One line per repository with pull requests merged since; raise RuntimeError
    when gh cannot be read."""
    if not owners:
        return []
    merged = search_pull_requests(
        "--merged-at",
        f">={since.isoformat(timespec='seconds')}",
        *flag_each("--owner", owners),
        is_merged=True,
    )
    by_repository: dict[str, list[str]] = {}
    for pull_request in merged:
        repository = pull_request["repository"]["nameWithOwner"]
        by_repository.setdefault(repository, []).append(
            f"#{pull_request['number']} {clip(pull_request['title'])}"
        )
    return [
        f"- {repository}: {len(titles)} merged: {'; '.join(titles)}"
        for repository, titles in sorted(by_repository.items())
    ]


def collect_changes(
    projects: list[Project], since: datetime, merged: list[str]
) -> list[str]:
    """The section's lines after its heading: the tasks done per goal, projects in the
    given order, then the merged pull requests' lines (read apart); the first
    CHANGES_SHOWN, the rest counted."""
    with ThreadPoolExecutor() as pool:  # mostly waiting on git
        done = pool.map(lambda project: tasks_done(project, since), projects)
        lines = [line for project_lines in done for line in project_lines]
    lines += merged
    if not lines:
        return ["Nothing changed."]
    more = len(lines) - CHANGES_SHOWN
    return lines[:CHANGES_SHOWN] + ([f"… and {more} more"] if more > 0 else [])
