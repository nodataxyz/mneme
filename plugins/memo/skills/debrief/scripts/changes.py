"""The overview's Changed since you last looked (the machine only).

The last look, kept in ~/.cache/mneme/last-looked: each notebook repository's (a store,
or a clone holding its own notebook) latest commit when it was last read, and a time:
the pull requests' search starts there, and a repository with no commit recorded
reads from its last commit before it (or before its own, kept while it cannot be
read). The first time: a day ago, no commit.

What changed since, read-only:
  - the tasks done, per goal if any (questions and actions included): the open items of a
    project's TODO.md at its repository's commit of the last look (a repository not
    recorded: its last commit dated before the look) that are open nowhere in it at
    its latest commit, ticked or deleted. Commits, not file edits: folio-sync commits
    a store's edits within minutes, so an edit shows once it is synced, and a commit
    pulled after the look shows whatever its date. Items are matched by their line,
    the user's answer left out: a task moved to another goal is still open, a
    reworded one is done. A goal whose name is gone is said closed;
  - the pull requests merged in the owners' repositories (gh search).
A repository git cannot read is said not read and keeps where it was (its commit, else
the look's time, kept as its own), so the next look reads it from the same point while
the others move on (next_look); a project git cannot read holds back its whole store.
A recorded commit gone (a rebase) falls back to the last commit before the look.
"""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from health import describe_exit
from projects import Project
from waiting import (
    SEARCH_LIMIT,
    TODO_FILE,
    flag_each,
    name_place,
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
    """When the user last looked: where the pull requests' search starts, and where
    each notebook repository's tasks are read from."""

    time: datetime
    commits: dict[str, str] = field(default_factory=dict)  # repository path: commit
    # A repository not read and never recorded: read from its last commit before this.
    since: dict[str, datetime] = field(default_factory=dict)

    def find_since(self, repository: str) -> datetime:
        """When a repository with no commit recorded is read from."""
        return self.since.get(repository, self.time)


def read_last_look(now: datetime) -> LastLook:
    """The last look; FIRST_LOOK before now, no commit, the first time."""
    try:
        text = (Path.home() / LAST_LOOK).read_text(encoding="utf-8")
        record = json.loads(text)
        return LastLook(
            datetime.fromisoformat(record["time"]).astimezone(),
            dict(record["commits"]),
            {
                repository: datetime.fromisoformat(moment).astimezone()
                for repository, moment in record.get("since", {}).items()
            },
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return LastLook(now - FIRST_LOOK)


def record_last_look(look: LastLook) -> None:
    """Keep the look; raise OSError when it cannot be written."""
    path = Path.home() / LAST_LOOK
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "time": look.time.isoformat(),
        "commits": look.commits,
        "since": {r: moment.isoformat() for r, moment in look.since.items()},
    }
    path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def next_look(
    look: LastLook,
    now: datetime,
    commits: dict[str, str],
    failed: set[str],
    is_merged_read: bool,
) -> LastLook:
    """The look to record: each repository read at its latest commit (commits), each
    one not read (failed) where it was; the time now once the pull requests were read."""
    kept = {r: commit for r, commit in look.commits.items() if r in failed}
    pinned = {r: look.find_since(r) for r in failed if r not in look.commits}
    return LastLook(now if is_merged_read else look.time, kept | commits, pinned)


class GitError(Exception):
    """git could not read a repository: its Changed is not read."""


def read_git(
    repository: Path, *arguments: str, accepted: tuple[int, ...] = (0,), given: str = ""
) -> tuple[int, str]:
    """(git's exit code in repository, given on its input, its output); GitError on a
    code not accepted (unlike projects.git, which reads a failure as no output)."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repository), *arguments],
            input=given,
            capture_output=True,
            encoding="utf-8",
            errors="replace",  # a file in another encoding is still read
            check=False,
        )
    except OSError as error:  # git is missing
        raise GitError(str(error)) from error
    if result.returncode not in accepted:
        raise GitError(describe_exit(result))
    return result.returncode, result.stdout


def find_head(repository: Path) -> str:
    """The repository's latest commit; "" when it has none: no git history (folio check
    reports a store that is no repository) or an empty repository."""
    if not (repository / ".git").exists():
        return ""
    code, commit = read_git(
        repository, "rev-parse", "--verify", "--quiet", "HEAD", accepted=(0, 1)
    )
    return commit.strip() if code == 0 else ""


def find_commit_before(repository: Path, moment: datetime) -> str:
    """The repository's last commit dated before moment; "" when none."""
    _, commit = read_git(
        repository, "rev-list", "-1", f"--before={moment.isoformat()}", "HEAD"
    )
    return commit.strip()


def holds(repository: Path, name: str) -> bool:
    """Whether the repository holds the object named (a commit, which a rebase can
    drop; a file at a commit); git fails only when it cannot read the repository."""
    _, output = read_git(
        repository, "cat-file", "--batch-check=%(objecttype)", given=f"{name}\n"
    )
    return not output.rstrip().endswith(" missing")


def read_at(repository: Path, commit: str, path: str) -> str:
    """The file's text at commit, which exists; "" when the file did not exist there."""
    name = f"{commit}:./{path}"  # as diff reads it
    return read_git(repository, "show", name)[1] if holds(repository, name) else ""


def clip(text: str) -> str:
    """The text, cut to TITLE_CHARS with an ellipsis."""
    return text if len(text) <= TITLE_CHARS else text[: TITLE_CHARS - 1] + "…"


def list_tasks_done(project: Project, look: LastLook, head: str) -> list[str]:
    """One line per goal with tasks done since the look, "<project> › <goal>: <n> done:
    <titles>", then one for the tasks of no goal."""
    repository = project.home.parent  # a notebook is a folder of its repository
    path = f"{project.home.name}/{TODO_FILE}"
    if not head:
        return []
    then = look.commits.get(str(repository), "")
    if not then or not holds(repository, f"{then}^{{commit}}"):
        then = find_commit_before(repository, look.find_since(str(repository)))
    if not then or then == head:
        return []
    code, _ = read_git(
        repository, "diff", "--quiet", then, head, "--", path, accepted=(0, 1)
    )
    if code == 0:  # unchanged
        return []
    _, old_items = parse_todo(read_at(repository, then, path))
    new_headings, new_items = parse_todo(read_at(repository, head, path))
    new_goals = {strip_goal_title(heading) for heading in new_headings}
    still_open = {strip_answer(item.title) for item in new_items}
    done: dict[str, list[str]] = {}  # by goal, "" for none
    for item in old_items:
        if strip_answer(item.title) not in still_open:
            done.setdefault(item.section, []).append(item.title)
    lines = []
    for goal in sorted(done, key=lambda goal: not goal):  # the goals' first
        titles = done[goal]
        name = strip_goal_title(goal)
        where = name_place(project.label, name)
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


def read_head(repository: Path) -> str | GitError:
    """The repository's latest commit (find_head), or why git could not read it."""
    try:
        return find_head(repository)
    except GitError as error:
        return error


def name_repository(repository: Path) -> str:
    """The repository's path, from ~ when under home."""
    if repository.is_relative_to(Path.home()):
        return f"~/{repository.relative_to(Path.home())}"
    return str(repository)


def read_tasks_done(project: Project, look: LastLook, head: str) -> list[str] | str:
    """The project's tasks done since the look, or the line saying git could not read
    them."""
    try:
        return list_tasks_done(project, look, head)
    except GitError as error:
        return f"- {project.label}: not read: {error}"


def collect_changes(
    projects: list[Project],
    look: LastLook,
    now: datetime,
    merged: list[str],
    merged_failure: str = "",
) -> tuple[list[str], LastLook]:
    """The section's lines after its heading (what could not be read first, so the cut
    never hides it: what git could not, and merged_failure, the merged pull requests'
    search failing; then the tasks done, per goal if any, projects in the given order; then
    the merged pull requests' lines, read apart; the first CHANGES_SHOWN, the others
    named on one more), and the next look (next_look)."""
    repositories = list(dict.fromkeys(p.home.parent for p in projects))  # one per store
    with ThreadPoolExecutor() as pool:  # mostly waiting on git
        read = dict(zip(repositories, pool.map(read_head, repositories), strict=True))
        heads = {r: head for r, head in read.items() if isinstance(head, str)}
        errors = {r: head for r, head in read.items() if isinstance(head, GitError)}
        readable = [project for project in projects if project.home.parent in heads]
        results = pool.map(
            lambda project: read_tasks_done(project, look, heads[project.home.parent]),
            readable,
        )
        not_read = [
            f"- {name_repository(repository)}: not read: {error}"
            for repository, error in errors.items()
        ]
        failed = {str(repository) for repository in errors}
        done: list[str] = []
        for project, result in zip(readable, results, strict=True):
            if isinstance(result, str):  # its store held back, siblings included
                not_read.append(result)
                failed.add(str(project.home.parent))
            else:
                done += result
    failures = [*not_read, *([merged_failure] if merged_failure else [])]
    lines = [*failures, *done, *merged]
    commits = {str(r): h for r, h in heads.items() if h and str(r) not in failed}
    rest = lines[CHANGES_SHOWN:]
    if rest:  # named, since the next look starts after them
        names = dict.fromkeys(line[2:].split(":")[0] for line in rest)
        lines = [*lines[:CHANGES_SHOWN], f"… and {len(rest)} more: {', '.join(names)}"]
    look = next_look(look, now, commits, failed, not merged_failure)
    return lines or ["Nothing changed."], look
