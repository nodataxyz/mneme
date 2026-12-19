"""The overview's Changed since you last looked (the machine only).

The last look, kept in ~/.cache/mneme/last-looked: where the pull requests' search
starts, and a cursor per notebook repository (a store, or a clone holding its own
notebook): its latest commit when last read, and when. The first time: a day ago, no
cursor; a repository with none is read from the look's time.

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
A repository git cannot read is said not read and keeps its cursor, as one this look
did not see, so the next look reads it from the same point while the others move on
(next_look); a project git cannot read holds back its whole store. A recorded commit
gone (a rebase) falls back to the last commit before its cursor's time.
"""

import errno
import json
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import lib_path  # noqa: F401 - memo's lib/ on the path, for todo_format
from health import describe_exit
from projects import Project
from repositories import shorten_home
from todo_format import TODO_FILE, parse, strip_answer
from waiting import (
    SEARCH_LIMIT,
    flag_each,
    name_place,
    search_pull_requests,
)

LAST_LOOK = ".cache/mneme/last-looked"  # under home
FIRST_LOOK = timedelta(days=1)  # how far back the first overview reads
CHANGES_SHOWN = 5  # lines; the others named on one more
TASKS_NAMED = 3  # a goal's done tasks named on its line; the rest are counted
TITLE_CHARS = 60


@dataclass(frozen=True)
class Cursor:
    """Where a notebook repository's tasks are read from: its latest commit when last
    read, and when; a repository git could not read yet: no commit, since the look it
    was first missed. A commit is gone after a rebase (a clone holding its own
    notebook) or a store's history rewritten by hand (folio-sync merges): its time is
    then the fallback, by committer date, so a rebased commit's tasks may show twice."""

    commit: str
    since: datetime


@dataclass
class LastLook:
    """When the user last looked: where the pull requests' search starts, and each
    notebook repository's cursor (one with none: read from the look's time)."""

    time: datetime
    cursors: dict[str, Cursor] = field(default_factory=dict)  # by repository path

    def find_cursor(self, repository: str) -> Cursor:
        """The repository's cursor; none recorded: no commit, since the look."""
        return self.cursors.get(repository, Cursor("", self.time))


def parse_cursors(record: dict) -> dict[str, Cursor]:
    """The record's cursors; a record of the former format (commits, one time): each
    commit since the look's time."""
    if "cursors" in record:
        return {
            repository: Cursor(
                cursor["commit"], datetime.fromisoformat(cursor["since"]).astimezone()
            )
            for repository, cursor in record["cursors"].items()
        }
    since = datetime.fromisoformat(record["time"]).astimezone()
    return {
        repository: Cursor(commit, since)
        for repository, commit in record["commits"].items()
    }


def read_last_look(now: datetime) -> LastLook:
    """The last look; FIRST_LOOK before now, no cursor, the first time."""
    try:
        text = (Path.home() / LAST_LOOK).read_text(encoding="utf-8")
        record = json.loads(text)
        time = datetime.fromisoformat(record["time"]).astimezone()
        return LastLook(time, parse_cursors(record))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return LastLook(now - FIRST_LOOK)


# fsync's errors for a filesystem that cannot sync (FUSE, some network mounts).
SYNC_UNSUPPORTED = (errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP)


def record_last_look(look: LastLook) -> None:
    """Keep the look; raise OSError when it cannot be written."""
    path = Path.home() / LAST_LOOK
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "time": look.time.isoformat(),
        "cursors": {
            repository: {"commit": cursor.commit, "since": cursor.since.isoformat()}
            for repository, cursor in look.cursors.items()
        },
    }
    # A file of its own, synced where the filesystem can, then renamed over it: never
    # read half-written, even while another overview writes (the last renamed wins).
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=path.name, delete=False
    ) as written:
        temporary = Path(written.name)
        try:
            written.write(json.dumps(record, indent=1) + "\n")
            written.flush()
            try:
                os.fsync(written.fileno())
            except OSError as error:  # some mounts cannot sync; any other error is one
                if error.errno not in SYNC_UNSUPPORTED:
                    raise
            written.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)  # gone once renamed


def next_look(
    look: LastLook,
    now: datetime,
    heads: dict[str, str],
    failed: set[str],
    is_merged_read: bool,
) -> LastLook:
    """The look to record: each repository read at its head, since now; each one not
    read, or not seen but still there, where it was (one never recorded: since the
    look); the time now once the pull requests were read."""
    cursors = {r: cursor for r, cursor in look.cursors.items() if Path(r).exists()}
    cursors |= {repository: look.find_cursor(repository) for repository in failed}
    cursors |= {repository: Cursor(head, now) for repository, head in heads.items()}
    return LastLook(now if is_merged_read else look.time, cursors)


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
    cursor = look.find_cursor(str(repository))
    then = cursor.commit
    if not then or not holds(repository, f"{then}^{{commit}}"):  # none, or rebased
        then = find_commit_before(repository, cursor.since)
    if not then or then == head:
        return []
    code, _ = read_git(
        repository, "diff", "--quiet", then, head, "--", path, accepted=(0, 1)
    )
    if code == 0:  # unchanged
        return []
    old_items = parse(read_at(repository, then, path)).open_items()
    new = parse(read_at(repository, head, path))
    new_goals = {goal.name for goal in new.goals}
    still_open = {strip_answer(item.title) for item in new.open_items()}
    done: dict[str, list[str]] = {}  # by goal, "" for none
    for item in old_items:
        if strip_answer(item.title) not in still_open:
            done.setdefault(item.goal, []).append(item.title)
    lines = []
    for goal in sorted(done, key=lambda goal: not goal):  # the goals' first
        titles = done[goal]
        where = name_place(project.label, goal)
        is_closed = goal and goal not in new_goals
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
    failures: list[str] | None = None,
    is_merged_read: bool = True,
) -> tuple[list[str], LastLook]:
    """The section's lines after its heading (what could not be read first, so the cut
    never hides it: what git could not, then the caller's failures, such as the merged
    pull requests' search; then the tasks done, per goal if any, projects in the given order; then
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
            f"- {shorten_home(str(repository))}: not read: {error}"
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
    lines = [*not_read, *(failures or []), *done, *merged]
    read_heads = {  # one with no commit yet keeps none: read from the look's time
        str(repository): head
        for repository, head in heads.items()
        if head and str(repository) not in failed
    }
    rest = lines[CHANGES_SHOWN:]
    if rest:  # named, since the next look starts after them
        names = dict.fromkeys(line[2:].split(":")[0] for line in rest)
        lines = [*lines[:CHANGES_SHOWN], f"… and {len(rest)} more: {', '.join(names)}"]
    look = next_look(look, now, read_heads, failed, is_merged_read)
    return lines or ["Nothing changed."], look
