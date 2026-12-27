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
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

import lib_path  # noqa: F401 - memo's lib/ on the path, for todo_format and places
from health import run_command
from places import LOCAL_NOTEBOOK, STORE_FOLDER, find_owner
from repositories import shorten_home
from todo_format import TODO_FILE, parse

# Most pull requests read per GitHub query.
SEARCH_LIMIT = 100
# Items shown on the overview; the rest are counted, for /triage.
WAITS_ON_YOU_SHOWN = 5
DEPENDABOT = "dependabot"  # in its login: dependabot[bot], app/dependabot


def read_setting(name: str) -> list[str]:
    """The words of environment variable <name>; empty when unset."""
    return os.environ.get(name, "").split()


def flag_each(flag: str, values: list[str]) -> list[str]:
    """<flag> before each value: --owner a --owner b."""
    return [argument for value in values for argument in (flag, value)]


def search_pull_requests(*qualifiers: str, is_merged: bool = False) -> list[dict]:
    """Open (or merged) pull requests matching gh search <qualifiers>; raise
    RuntimeError on failure."""
    state = ["--merged"] if is_merged else ["--state", "open"]
    result = subprocess.run(
        ["gh", "search", "prs", *state, "--limit", str(SEARCH_LIMIT)]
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
    goal: str = ""  # a TODO.md item's: its goal, if any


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


def name_place(project: str, goal: str) -> str:
    """Where a task is: "<project> › <goal>", or the project alone for no goal."""
    return f"{project} › {goal}" if goal else project


def read_user_group(label: str, todo_file: Path) -> Group | None:
    """The unanswered questions and actions of one TODO.md as a group, questions first,
    each with its goal, if any; None for no file or no item."""
    try:
        items = parse(todo_file.read_text(encoding="utf-8")).open_items()
    except FileNotFoundError:
        return None  # a notebook without a TODO.md
    except (OSError, UnicodeDecodeError) as error:
        return Group("", note=f"not read: {todo_file}: {error}")
    on_user = sorted(
        (item for item in items if item.is_on_user()),
        key=lambda item: not item.title.startswith("?"),
    )
    if not on_user:
        return None
    return Group(
        f"### {label} · {todo_file}",
        [
            Item(
                item.text,
                str(todo_file),
                goal=item.goal,
            )
            for item in on_user
        ],
        project=label,
    )


def no_store(owner: str) -> str:
    """Why the owner has no store: a `not set up` note."""
    return f"not set up: no notebook store at ~/*/{owner}/{STORE_FOLDER}"


def read_store_groups(owners: list[str]) -> list[Group]:
    """The questions and actions of the TODO.md of every notebook of the owners."""
    groups = []
    for owner in owners:
        found = find_owner(owner)
        if not found.stores:
            groups.append(Group("", note=no_store(owner)))
        for name, notebook in found.notebooks.items():
            todo_file = notebook.path / TODO_FILE
            if group := read_user_group(f"{owner}/{name}", todo_file):
                groups.append(group)
    return groups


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
    group = read_user_group(label, notebook / TODO_FILE)
    return [group] if group else []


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


def read_waiting(root: Path | None, names: set[str]) -> Waiting:
    """What waits on the user, on the machine or in root's repository (names)."""
    login = os.environ.get("DEBRIEF_USER_LOGIN", "").strip()
    go_repositories = read_setting("DEBRIEF_GO_REPOSITORIES")
    owners = read_setting("DEBRIEF_OWNERS")
    waiting = Waiting()
    if not owners:
        waiting.note = "not set up: DEBRIEF_OWNERS is not set"
        return waiting
    if root:
        owned = owned_repositories(names, owners)
        qualifiers = flag_each("--repo", owned)
        go_repositories = [name for name in go_repositories if name.lower() in owned]
        waiting.todo_files = read_repository_groups(root)
    else:
        qualifiers = flag_each("--owner", owners)
        waiting.todo_files = read_store_groups(owners)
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
            lines += [f"- {item.text}" for item in group.items]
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


def rank_projects(order: list[str]) -> Callable[[str], tuple[int, str]]:
    """The sort key of a project's <owner>/<name>: those in <order> first, in it, then
    the others by name."""
    rank = {name: index for index, name in enumerate(order)}
    return lambda name: (rank.get(name, len(rank)), name)


def order_items(
    waiting: Waiting, order: list[str]
) -> tuple[list[tuple[Group, Item]], int]:
    """Every item with its group, in the order that numbers them, and how many are
    questions and actions: those first (questions, then actions; each, the projects' in
    <order> (<owner>/<name>), then the others'; within a project, its goals' items
    first), then the pull requests by group, Dependabot's folded."""
    rank = rank_projects(order)
    asked = sorted(  # stable: a project's own order kept
        ((group, item) for group in waiting.todo_files for item in group.items),
        key=lambda pair: (
            not pair[1].text.startswith("?"),
            rank(pair[0].project),
            not pair[1].goal,
        ),
    )
    pull_requests = [
        (group, item)
        for group in waiting.pull_requests
        for item in fold_dependabot(group.items)
    ]
    return asked + pull_requests, len(asked)


def describe_item(group: Group, item: Item) -> str:
    """An item on its own line: "<text> · <project>[ › <goal>] · <link>"."""
    return (
        f"{item.text} · {name_place(group.project, item.goal)}"
        f" · {shorten_home(item.link)}"
    )


def list_unread_notes(waiting: Waiting) -> list[str]:
    """The groups not set up, not read or incomplete, each said once."""
    notes = [group.note for group in waiting.pull_requests + waiting.todo_files]
    notes += [waiting.note, waiting.pull_request_note]
    return list(dict.fromkeys(note for note in notes if note))


def group_by_project(
    waiting: Waiting, order: list[str]
) -> dict[str, list[tuple[int, Group, Item]]]:
    """Every item with its overview number, by project: those in <order>, then the
    others by name. A pull request's project is its repository (case aside, as GitHub
    and a folder may write it differently)."""
    asked_in = [group.project for group in waiting.todo_files if group.project]
    label_of = {name.lower(): name for name in [*order, *asked_in]}
    projects: dict[str, list[tuple[int, Group, Item]]] = {}
    for number, (group, item) in enumerate(order_items(waiting, order)[0], 1):
        repository = label_of.get(item.repository.lower(), item.repository)
        label = group.project or repository
        projects.setdefault(label, []).append((number, group, item))
    return {
        label: projects[label] for label in sorted(projects, key=rank_projects(order))
    }


def render_project(items: list[tuple[int, Group, Item]]) -> list[str]:
    """A project's items for /triage: by goal, then those of no goal, then its pull
    requests; each with its number, and a pull request with what it waits for and its
    link."""
    by_goal: dict[str, list[str]] = {}
    pull_requests: list[str] = []
    for number, group, item in items:
        if group.waits_for:
            pull_requests.append(
                f"{number}. {item.text} · your {group.waits_for} · {item.link}"
            )
        else:
            by_goal.setdefault(item.goal, []).append(f"{number}. {item.text}")
    no_goal = by_goal.pop("", [])
    lines = []
    for goal, texts in by_goal.items():
        lines += [f"### Goal: {goal}", *texts]
    for heading, texts in (("No goal", no_goal), ("Pull requests", pull_requests)):
        lines += [f"### {heading}", *texts] if texts else []
    return lines


def render_needs_you(waiting: Waiting, order: list[str]) -> list[str]:
    """/triage's list: every item under its project, "## <owner>/<name>[ · <its
    TODO.md>]", then one line naming the groups not set up, not read or incomplete."""
    projects = group_by_project(waiting, order)
    count = sum(len(items) for items in projects.values())
    lines = [f"# Needs you, {count} item(s) in {len(projects)} project(s)"]
    for label, items in projects.items():
        todo_files = [item.link for _, group, item in items if group.project]
        lines.append(" · ".join([f"## {label}", *map(shorten_home, todo_files[:1])]))
        lines += render_project(items)
    lines += [] if projects else ["Nothing waits on you."]
    if unread := list_unread_notes(waiting):
        lines.append(f"- {'; '.join(unread)}: `/debrief detail`")
    return lines


def render_waits_on_you(waiting: Waiting, order: list[str]) -> list[str]:
    """The overview's: the first questions and actions, numbered as /triage numbers
    them, the rest counted (pull requests included), then the groups not set up, not
    read or incomplete."""
    items, asked = order_items(waiting, order)
    shown = min(asked, WAITS_ON_YOU_SHOWN)
    lines = ["# Waits on you"]
    lines += [
        f"{number}. {describe_item(*pair)}"
        for number, pair in enumerate(items[:shown], 1)
    ]
    if not items:
        lines.append("Nothing waits on you.")
    elif not shown:
        lines.append("No question or action: pull requests only.")
    if len(items) > shown:
        lines.append(f"… and {len(items) - shown} more: `/triage`")
    if unread := list_unread_notes(waiting):
        lines.append(f"- {'; '.join(unread)}: `/debrief detail`")
    return lines
