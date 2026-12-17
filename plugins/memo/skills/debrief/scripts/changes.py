"""The overview's Changed since you last looked (the machine only).

The last look, kept in ~/.cache/mneme/last-looked: the time of the last overview whose
Changed was read in full, and the latest commit then of each notebook repository (a
store, or a clone holding its own notebook). The first time: a day ago, no commit.

What changed since, read-only:
  - per goal, the tasks done (questions and actions included): the open items of a
    project's TODO.md at its repository's commit of the last look (a repository not
    recorded: its last commit dated before the look) that are open nowhere in it at
    its latest commit, ticked or deleted. Commits, not file edits: folio-sync commits
    a store's edits within minutes, so an edit shows once it is synced, and a commit
    pulled after the look shows whatever its date. Items are matched by their line,
    the user's answer left out: a task moved to another goal is still open, a
    reworded one is done. A goal whose name is gone is said closed;
  - the pull requests merged in the owners' repositories (gh search).
"""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from health import run_command
from projects import Project
from waiting import (
    SEARCH_LIMIT,
    TODO_FILE,
    flag_each,
    list_goals,
    parse_todo,
    search_pull_requests,
    strip_answer,
    strip_goal_title,
)

LAST_LOOK = ".cache/mneme/last-looked"  # under home
FIRST_LOOK = timedelta(days=1)  # how far back the first overview reads
CHANGES_SHOWN = 5  # lines; the others named on one more
TASKS_NAMED = 3  # a goal's done tasks named on its line; the rest are counted
TITLE_CHARS = 60


@dataclass
class LastLook:
    """When the user last looked, and each notebook repository's latest commit then."""

    time: datetime
    commits: dict[str, str] = field(default_factory=dict)  # repository path: commit


def read_last_look(now: datetime) -> LastLook:
    """The last look; FIRST_LOOK before now, no commit, the first time."""
    try:
        text = (Path.home() / LAST_LOOK).read_text(encoding="utf-8")
        record = json.loads(text)
        return LastLook(
            datetime.fromisoformat(record["time"]).astimezone(), dict(record["commits"])
        )
    except (OSError, ValueError, KeyError, TypeError):
        return LastLook(now - FIRST_LOOK)


def record_last_look(look: LastLook) -> None:
    """Keep the look; raise OSError when it cannot be written."""
    path = Path.home() / LAST_LOOK
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"time": look.time.isoformat(), "commits": look.commits}
    path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def git(repository: Path, *arguments: str) -> tuple[bool, str]:
    """(whether git succeeded in repository, its output stripped)."""
    is_ok, output, _ = run_command(["git", "-C", str(repository), *arguments])
    return is_ok, output.strip()


def find_head(repository: Path) -> str:
    """The repository's latest commit; "" when it is none or has none."""
    is_ok, commit = git(repository, "rev-parse", "--verify", "--quiet", "HEAD")
    return commit if is_ok else ""


def find_commit_before(repository: Path, moment: datetime) -> str:
    """The repository's last commit dated before moment; "" when none."""
    is_ok, commit = git(
        repository, "rev-list", "-1", f"--before={moment.isoformat()}", "HEAD"
    )
    return commit if is_ok else ""


def read_at(repository: Path, commit: str, path: str) -> str:
    """The file's text at commit; "" when it did not exist there."""
    is_ok, output, _ = run_command(
        ["git", "-C", str(repository), "show", f"{commit}:./{path}"]  # as diff reads it
    )
    return output if is_ok else ""


def clip(text: str) -> str:
    """The text, cut to TITLE_CHARS with an ellipsis."""
    return text if len(text) <= TITLE_CHARS else text[: TITLE_CHARS - 1] + "…"


def list_tasks_done(project: Project, look: LastLook, head: str) -> list[str]:
    """One line per goal with tasks done since the look, "<project> › <goal>: <n> done:
    <titles>", then one for the tasks of no goal (upkeep, the former format's)."""
    repository = project.home.parent  # a notebook is a folder of its repository
    path = f"{project.home.name}/{TODO_FILE}"
    then = look.commits.get(str(repository)) or find_commit_before(
        repository, look.time
    )
    if not head or not then or then == head:
        return []
    is_unchanged, _ = git(repository, "diff", "--quiet", then, head, "--", path)
    if is_unchanged:
        return []
    old_headings, old_items = parse_todo(read_at(repository, then, path))
    new_headings, new_items = parse_todo(read_at(repository, head, path))
    goals = list_goals(old_headings) or []
    new_goals = {strip_goal_title(heading) for heading in new_headings}
    still_open = {strip_answer(item.title) for item in new_items}
    done: dict[str, list[str]] = {}  # by goal, "" for none
    for item in old_items:
        if strip_answer(item.title) not in still_open:
            goal = item.section if item.section in goals else ""
            done.setdefault(goal, []).append(item.title)
    lines = []
    for goal in sorted(done, key=lambda goal: not goal):  # the goals' first
        titles = done[goal]
        name = strip_goal_title(goal)
        where = f"{project.label} › {name}" if goal else project.label
        is_closed = goal and name not in new_goals
        named = "; ".join(clip(title) for title in titles[:TASKS_NAMED])
        more = len(titles) - TASKS_NAMED
        lines.append(
            f"- {where}{' (goal closed)' if is_closed else ''}: {len(titles)} done:"
            f" {named}{f' and {more} more' if more > 0 else ''}"
        )
    return lines


def read_merged_pull_requests(owners: list[str], since: datetime) -> list[str]:
    """One line per repository with pull requests merged since, and one saying when
    the search was cut; raise RuntimeError when gh cannot be read."""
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
    lines = [
        f"- {repository}: {len(titles)} merged: {'; '.join(titles)}"
        for repository, titles in sorted(by_repository.items())
    ]
    if len(merged) >= SEARCH_LIMIT:
        lines.append(
            f"- pull requests merged: incomplete: the first {SEARCH_LIMIT} only"
        )
    return lines


def collect_changes(
    projects: list[Project], look: LastLook, merged: list[str]
) -> tuple[list[str], dict[str, str]]:
    """The section's lines after its heading (the tasks done per goal, projects in the
    given order, then the merged pull requests' lines, read apart; the first
    CHANGES_SHOWN, the others named on one more), and each notebook repository's
    latest commit, for the next look."""
    repositories = sorted({project.home.parent for project in projects})
    with ThreadPoolExecutor() as pool:  # mostly waiting on git
        heads = dict(zip(repositories, pool.map(find_head, repositories), strict=True))
        done = pool.map(
            lambda project: list_tasks_done(project, look, heads[project.home.parent]),
            projects,
        )
        lines = [line for project_lines in done for line in project_lines]
    commits = {str(repository): head for repository, head in heads.items() if head}
    lines += merged
    if not lines:
        return ["Nothing changed."], commits
    rest = lines[CHANGES_SHOWN:]
    if rest:  # named, since the next look starts after them
        names = dict.fromkeys(line[2:].split(":")[0] for line in rest)
        rest_line = f"… and {len(rest)} more: {', '.join(names)}"
        return [*lines[:CHANGES_SHOWN], rest_line], commits
    return lines, commits
