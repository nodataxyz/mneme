"""What waits on the user: the Waiting on you section of /debrief.

Covers the machine (the owners below) or one repository: its GitHub
repositories (the clone's remotes of those owners) and its own notebook only.

Configured by the environment (Claude Code's `env` settings), so this public
repository names no one:
  DEBRIEF_OWNERS           owners whose repositories and notebook stores the
                           machine's report reads, separated by spaces; no
                           other is. Unset: the section says so and reads
                           nothing.
  DEBRIEF_USER_LOGIN       the user's GitHub login (gh runs as the agent's own
                           login, so not @me). Unset: its group says so.
  DEBRIEF_GO_REPOSITORIES  repositories, separated by spaces, whose every open
                           pull request waits for the user's go. Optional.

Sources, read-only:
  - GitHub, through `gh`, in the repositories of the owners (or the one
    repository) only:
      - open pull requests, not drafts, with the user's review requested;
      - open pull requests, not drafts, approved and not into `staging`: the
        agents merge their own there, so the rest wait for the user's merge;
      - every open pull request of each go repository.
    A pull request is listed once, in the first of these groups it falls in.
  - The questions and actions (`? `, `! `) of each TODO.md managed by `todo`,
    in the owners' notebooks (memo's places: each notebook of their stores,
    ~/*/<owner>/notebooks, marked by folio's .folio and .notebook, and their clones'
    own), or the repository's own notebook (`folio --dir` in its clone); questions
    first; ticked and answered items are left out: they wait on Claude.

A setting or store missing is a `not set up` line in its group; a source that
cannot be read, a `not read` line: neither is raised.
"""

import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

import lib_path  # noqa: F401 - memo's lib/ on the path, for todo_format and places
from health import run_command
from places import LOCAL_NOTEBOOK
from projects import Projects, read_todo
from repositories import read_setting, shorten_home
from todo_format import TODO_FILE, TodoFile
from todo_format import Item as Task

# Most pull requests read per GitHub query.
SEARCH_LIMIT = 100
DEPENDABOT = "dependabot"  # in its login: dependabot[bot], app/dependabot


def flag_each(flag: str, values: list[str]) -> list[str]:
    """<flag> before each value: --owner a --owner b."""
    return [argument for value in values for argument in (flag, value)]


def search_pull_requests(*qualifiers: str) -> list[dict]:
    """Open pull requests matching gh search <qualifiers>; raise RuntimeError on
    failure."""
    result = subprocess.run(
        ["gh", "search", "prs", "--state", "open", "--limit", str(SEARCH_LIMIT)]
        + ["--json", "number,title,url,isDraft,author,repository"]
        + list(qualifiers),  # last: they may end with "--" and a query
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        message = result.stderr.strip().splitlines()
        raise RuntimeError(message[-1] if message else f"gh exited {result.returncode}")
    return json.loads(result.stdout)


def describe_pull_request(pull_request: dict) -> str:
    """repository#number, title, draft mark."""
    draft = " (draft)" if pull_request["isDraft"] else ""
    return (
        f"{pull_request['repository']['nameWithOwner']}#{pull_request['number']}"
        f" {pull_request['title']}{draft}"
    )


@dataclass
class Item:
    """One thing waiting: a pull request, or a TODO.md's question or action."""

    text: str  # a pull request's "<repository>#<number> <title>", or the item's
    link: str  # its URL, or its TODO.md's path
    repository: str = ""  # a pull request's: owner/name, its number, its author
    number: int = 0
    author: str = ""
    task: Task | None = None  # a TODO.md item's: itself


@dataclass
class Group:
    """A group of Waiting on you: its heading, items, and what kept it from being read."""

    heading: str  # "## …" or, a TODO.md's, "### <owner>/<notebook> · <path>"
    items: list[Item] = field(default_factory=list)
    note: str = ""  # "not set up: …", "not read: …" or "incomplete: …"
    project: str = ""  # a TODO.md's only: <owner>/<notebook>
    waits_for: str = ""  # pull requests' only: your "review", "merge" or "go"


def read_pull_request_groups(
    scope_qualifiers: list[str], login: str, go_repositories: list[str]
) -> list[Group]:
    """The pull request groups, each pull request in the first that holds it."""
    approved = ["--draft=false", "--review", "approved", "--", "-base:staging"]
    # (its group, gh search qualifiers or None when a setting it needs is missing)
    searches: list[tuple[Group, list[str] | None]] = [
        (
            Group(f"## Review requested from {login or 'you'}", waits_for="review"),
            [*scope_qualifiers, "--draft=false", "--review-requested", login]
            if login
            else None,
        ),
        (
            Group("## Approved, waiting for your merge", waits_for="merge"),
            [*scope_qualifiers, *approved],
        ),
        *(
            (
                Group(f"## {repository}, waiting for your go", waits_for="go"),
                ["--repo", repository],
            )
            for repository in go_repositories
        ),
    ]
    listed_urls: set[str] = set()
    groups: list[Group] = []
    with ThreadPoolExecutor(max_workers=len(searches)) as pool:
        started = [
            (
                group,
                None if query is None else pool.submit(search_pull_requests, *query),
            )
            for group, query in searches
        ]
        for group, search in started:
            groups.append(group)
            if search is None:
                group.note = "not set up: DEBRIEF_USER_LOGIN is not set"
                continue
            try:
                pull_requests = search.result()
            except (RuntimeError, OSError, json.JSONDecodeError) as error:
                group.note = f"not read: {error}"
                continue
            if len(pull_requests) >= SEARCH_LIMIT:
                group.note = f"incomplete: the first {SEARCH_LIMIT} only"
            for pull_request in pull_requests:
                if pull_request["url"] not in listed_urls:
                    listed_urls.add(pull_request["url"])
                    group.items.append(
                        Item(
                            describe_pull_request(pull_request),
                            pull_request["url"],
                            pull_request["repository"]["nameWithOwner"],
                            pull_request["number"],
                            pull_request["author"]["login"],
                        )
                    )
    return groups


def group_asked(label: str, todo_file: Path, todo: TodoFile) -> list[Group]:
    """A project's unanswered questions and actions as a group, in the file's order;
    none for no such item."""
    items = [
        Item(task.text, str(todo_file), task=task)
        for task in todo.open_items()
        if task.is_on_user()
    ]
    heading = f"### {label} · {todo_file}"
    return [Group(heading, items, project=label)] if items else []


def group_projects(projects: Projects) -> list[Group]:
    """The questions and actions of every project, or why its TODO.md was not read, then
    the owners without a store."""
    groups = []
    for project in projects.every:
        if project.todo_error:
            groups.append(Group("", note=project.todo_error))
        groups += group_asked(project.label, project.todo_file, project.todo)
    return groups + [Group("", note=note) for note in projects.no_stores]


def read_repository_groups(root: Path) -> list[Group]:
    """The questions and actions of the TODO.md in the notebook of root's clone."""
    if not shutil.which("folio"):
        return [Group("", note="not set up: folio is not installed")]
    has_notebook, output, why = run_command(["folio", "--dir"], cwd=root)
    notebook = Path(output.strip())
    if not has_notebook or not notebook.is_absolute():
        reason = why if not has_notebook else "folio --dir printed no folder"
        return [Group("", note=f"not set up: {reason}")]
    # Labelled as the machine's report labels it: <owner>/<notebook>, a local
    # notebook by its clone's name.
    is_local = notebook.resolve() == (root / LOCAL_NOTEBOOK).resolve()
    name = root.name if is_local else notebook.name
    label = f"{root.parent.name}/{name}"
    todo_file = notebook / TODO_FILE
    todo, error, _ = read_todo(todo_file)
    return [Group("", note=error)] if error else group_asked(label, todo_file, todo)


def owned_repositories(names: set[str], owners: list[str]) -> list[str]:
    """The names (lowercased owner/name) of the owners: a fork's upstream is a stranger's."""
    owner_names = {owner.lower() for owner in owners}
    return sorted(name for name in names if name.split("/")[0] in owner_names)


@dataclass
class Waiting:
    """What waits on the user, as read: rendered by collect_waiting or render_needs_you."""

    note: str = ""  # the section's own: no DEBRIEF_OWNERS
    pull_request_note: str = ""  # no GitHub remote of DEBRIEF_OWNERS
    pull_requests: list[Group] = field(default_factory=list)
    todo_files: list[Group] = field(default_factory=list)  # "### …" groups, or notes


def read_waiting(scope: Projects | Path, names: set[str] | None = None) -> Waiting:
    """What waits on the user: on the machine (its projects, as read), or in the
    repository of a clone (its GitHub names)."""
    login = os.environ.get("DEBRIEF_USER_LOGIN", "").strip()
    go_repositories = read_setting("DEBRIEF_GO_REPOSITORIES")
    owners = read_setting("DEBRIEF_OWNERS")
    waiting = Waiting()
    if not owners:
        waiting.note = "not set up: DEBRIEF_OWNERS is not set"
        return waiting
    if isinstance(scope, Path):
        owned = owned_repositories(names or set(), owners)
        qualifiers = flag_each("--repo", owned)
        go_repositories = [name for name in go_repositories if name.lower() in owned]
        waiting.todo_files = read_repository_groups(scope)
    else:
        qualifiers = flag_each("--owner", owners)
        waiting.todo_files = group_projects(scope)
    if qualifiers:
        waiting.pull_requests = read_pull_request_groups(
            qualifiers, login, go_repositories
        )
    else:
        waiting.pull_request_note = "not set up: no GitHub remote of DEBRIEF_OWNERS"
    return waiting


def collect_waiting(waiting: Waiting) -> list[str]:
    """The Detail's Waiting on you section: every group, every item, Dependabot's folded."""
    lines = ["# Waiting on you"]
    if waiting.note:
        lines.append(f"- {waiting.note}")
    else:
        if waiting.pull_request_note:
            lines.append(f"- {waiting.pull_request_note}")
        for group in waiting.pull_requests:
            lines.append(group.heading)
            lines += [f"- {group.note}"] if group.note else []
            lines += [
                f"- {item.text} · by {item.author} · {item.link}"
                for item in fold_dependabot(group.items)
            ]
        lines.append("## Questions and actions in the notebooks")
        for group in waiting.todo_files:
            lines += [group.heading] if group.heading else []
            lines += [f"- {group.note}"] if group.note else []
            questions_first = sorted(
                group.items, key=lambda item: not item.text.startswith("?")
            )
            lines += [f"- {item.text}" for item in questions_first]
    return lines


def fold_dependabot(items: list[Item]) -> list[Item]:
    """The items, a repository's Dependabot pull requests as one, where the first was."""
    dependabot: dict[str, list[Item]] = {}  # by repository, in order
    lines: list[Item | list[Item]] = []
    for item in items:
        if DEPENDABOT not in item.author:
            lines.append(item)
        elif item.repository in dependabot:
            dependabot[item.repository].append(item)
        else:
            lines.append(dependabot.setdefault(item.repository, [item]))
    return [
        line
        if isinstance(line, Item)
        else line[0]
        if len(line) == 1
        else replace(
            line[0],
            text=(
                f"{line[0].repository}: {len(line)} Dependabot pull requests"
                f" ({', '.join(f'#{item.number}' for item in line)})"
            ),
            link=f"https://github.com/{line[0].repository}/pulls/app%2Fdependabot",
        )
        for line in lines
    ]


def list_unread_notes(waiting: Waiting) -> list[str]:
    """The groups not set up, not read or incomplete, each said once."""
    notes = [f"pull requests {g.note}" for g in waiting.pull_requests if g.note]
    notes += [group.note for group in waiting.todo_files]
    notes += [waiting.note, waiting.pull_request_note]
    return list(dict.fromkeys(note for note in notes if note))


@dataclass
class ProjectWaits:
    """What waits on the user in one project, in order: its goals' questions and
    actions, in the file's order, those of no goal, then its pull requests, each with
    what it waits for (a repository's Dependabot ones as one)."""

    label: str
    tasks: list[Item] = field(default_factory=list)
    pull_requests: list[tuple[str, Item]] = field(default_factory=list)

    def count(self) -> int:
        """How many items wait there."""
        return len(self.tasks) + len(self.pull_requests)


def order_waits(waiting: Waiting, order: list[str]) -> list[ProjectWaits]:
    """What waits on the user, by project, as /debrief counts it and /triage lists it: those
    in <order> (<owner>/<name>), then the other repositories by name. A pull request's
    project is its repository's (case aside, as GitHub and a folder may write it
    differently)."""
    label_of = {label.lower(): label for label in order}
    waits: dict[str, ProjectWaits] = {}
    for group in waiting.todo_files:
        if group.items:
            tasks = sorted(
                group.items, key=lambda item: not (item.task and item.task.goal)
            )
            waits[group.project] = ProjectWaits(group.project, tasks)
    for group in waiting.pull_requests:
        for item in fold_dependabot(group.items):
            label = label_of.get(item.repository.lower(), item.repository)
            project = waits.setdefault(label, ProjectWaits(label))
            project.pull_requests.append((group.waits_for, item))
    rank = {label: index for index, label in enumerate(order)}
    return sorted(
        waits.values(), key=lambda each: (rank.get(each.label, len(rank)), each.label)
    )


def render_project(project: ProjectWaits, first: int) -> list[str]:
    """A project's items for /triage, numbered from first, under their goal; a pull
    request with what it waits for and its link."""
    sections: dict[str, list[str]] = {}
    for item in project.tasks:
        goal = item.task.goal if item.task else ""
        heading = f"### Goal: {goal}" if goal else "### No goal"
        sections.setdefault(heading, []).append(item.text)
    for waits_for, item in project.pull_requests:
        text = f"{item.text} · your {waits_for} · {item.link}"
        sections.setdefault("### Pull requests", []).append(text)
    lines, number = [], first
    for heading, texts in sections.items():
        lines.append(heading)
        for text in texts:
            lines.append(f"{number}. {text}")
            number += 1
    return lines


def render_needs_you(waiting: Waiting, order: list[str]) -> list[str]:
    """/triage's list: every item under its project, "## <owner>/<name>[ · <its
    TODO.md>]", numbered in the list's order, then one line naming the groups not set
    up, not read or incomplete."""
    projects = order_waits(waiting, order)
    count = sum(project.count() for project in projects)
    lines = [f"# Needs you, {count} item(s) in {len(projects)} project(s)"]
    first = 1
    for project in projects:
        todo_files = [shorten_home(item.link) for item in project.tasks[:1]]
        lines.append(" · ".join([f"## {project.label}", *todo_files]))
        lines += render_project(project, first)
        first += project.count()
    lines += [] if projects else ["Nothing waits on you."]
    if unread := list_unread_notes(waiting):
        lines.append(f"- {'; '.join(unread)}: `/debrief detail`")
    return lines
