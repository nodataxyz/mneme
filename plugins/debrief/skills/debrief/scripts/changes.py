"""The overview's Changed since you last looked (the machine only).

When the user last looked: the time the overview was last shown, kept in
~/.cache/mneme/last-looked (written after each overview); the first time, a day ago.

What changed since, read-only:
  - per goal, the tasks done: the open tasks of a project's TODO.md then that are
    open nowhere in it now, ticked or deleted, both as its git history has them (the
    store's, or the clone's for a clone's own notebook: folio-sync commits a store's
    edits within minutes; an edit not committed yet shows once it is, so nothing
    shows twice); a task moved to another goal is still open. A goal whose heading
    is gone is said closed;
  - the pull requests merged in the owners' repositories (gh search).
"""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from health import run_command
from projects import Project
from waiting import (
    SEARCH_LIMIT,
    TODO_FILE,
    flag_each,
    goal_names,
    goal_title,
    parse_todo,
)

LAST_LOOKED = ".cache/mneme/last-looked"  # under home
FIRST_LOOK = timedelta(days=1)  # how far back the first overview reads
CHANGES_SHOWN = 5  # lines; the rest are counted
TASKS_NAMED = 3  # a goal's done tasks named on its line; the rest are counted
TITLE_CHARS = 60
ANSWER = " → "  # an answer appended to an item's line: the item is the same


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


def read_text_at(path: Path, moment: datetime | None) -> str | None:
    """The file's text as its repository's history had it at moment (None: its latest
    commit): "" when it did not exist then; None when it is in no repository or cannot
    be read."""
    is_ok, output, _ = run_command(
        ["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"]
    )
    if not is_ok:
        return None
    root = Path(output.strip())
    before = [f"--before={moment.isoformat()}"] if moment else []
    is_ok, output, _ = run_command(
        ["git", "-C", str(root), "rev-list", "-1", *before, "HEAD"]
    )
    revision = output.strip()
    if not is_ok:
        return None
    if not revision:
        return ""  # the repository's history starts after moment
    relative = path.resolve().relative_to(root.resolve())
    is_ok, output, _ = run_command(
        ["git", "-C", str(root), "show", f"{revision}:{relative.as_posix()}"]
    )
    return output if is_ok else ""  # not tracked then: it did not exist


def clip(text: str) -> str:
    """The text, cut to TITLE_CHARS with an ellipsis."""
    return text if len(text) <= TITLE_CHARS else text[: TITLE_CHARS - 1] + "…"


def tasks_done(project: Project, since: datetime) -> list[str]:
    """One line per goal with tasks done since, "<project> › <goal>: <n> done:
    <titles>", then one for the tasks of no goal (upkeep, the former format's)."""
    todo_file = project.home / TODO_FILE
    before = read_text_at(todo_file, since)
    if not before:
        return []
    old_headings, old_items = parse_todo(before)
    new_headings, new_items = parse_todo(read_text_at(todo_file, None) or "")
    goals = goal_names(old_headings) or []
    still_open = {item.title.split(ANSWER)[0] for item in new_items}
    done: dict[str, list[str]] = {}  # by goal, "" for none
    for item in old_items:
        if item.title.split(ANSWER)[0] not in still_open:
            goal = item.section if item.section in goals else ""
            done.setdefault(goal, []).append(item.title)
    lines = []
    for goal in sorted(done, key=lambda goal: not goal):  # the goals' first
        titles = done[goal]
        where = f"{project.label} › {goal_title(goal)}" if goal else project.label
        is_closed = goal and goal not in new_headings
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
    result = subprocess.run(
        ["gh", "search", "prs", "--merged", "--limit", str(SEARCH_LIMIT)]
        + ["--merged-at", f">={since.isoformat(timespec='seconds')}"]
        + ["--json", "number,title,repository"]
        + flag_each("--owner", owners),
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        message = result.stderr.strip().splitlines()
        raise RuntimeError(message[-1] if message else f"gh exited {result.returncode}")
    by_repository: dict[str, list[str]] = {}
    for pull_request in json.loads(result.stdout):
        by_repository.setdefault(
            pull_request["repository"]["nameWithOwner"], []
        ).append(f"#{pull_request['number']} {clip(pull_request['title'])}")
    return [
        f"- {repository}: {len(merged)} merged: {'; '.join(merged)}"
        for repository, merged in sorted(by_repository.items())
    ]


def collect_changes(
    projects: list[Project], owners: list[str], since: datetime
) -> list[str]:
    """The section's lines after its heading: the tasks done per goal, then the pull
    requests merged, the first CHANGES_SHOWN, the rest counted."""
    with ThreadPoolExecutor() as pool:  # mostly waiting on git
        done = pool.map(lambda project: tasks_done(project, since), projects)
        lines = [line for project_lines in done for line in project_lines]
    try:
        lines += merged_pull_requests(owners, since) if owners else []
    except (RuntimeError, OSError, json.JSONDecodeError) as error:
        lines.append(f"- pull requests merged: not read: {error}")
    if not lines:
        return ["Nothing changed."]
    more = len(lines) - CHANGES_SHOWN
    return lines[:CHANGES_SHOWN] + ([f"… and {more} more"] if more > 0 else [])
