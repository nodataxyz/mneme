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
  - The questions and actions (`? `, `! `) of each TODO.md managed by memo's `todo`,
    in the owners' notebooks (find_notebooks: each notebook of their stores,
    ~/*/<owner>/notebooks, marked by folio's .folio and .notebook, and their clones'
    own), or the repository's own notebook (`folio --dir` in its clone); questions
    first; ticked and answered items are left out: they wait on Claude.
  - On the machine, open dream proposals in dixie's knowledge store
    (health.describe_open_proposals): they need no DEBRIEF_OWNERS.

A setting or store missing is a `not set up` line in its group; a source that
cannot be read, a `not read` line: neither is raised.
"""

import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from health import DREAM_COMMAND, describe_open_proposals, run_command
from repositories import (
    LOCAL_NOTEBOOK,
    NOTEBOOK_MARKER,
    STORE_MARKER,
    local_notebooks,
    shorten_home,
)

# An owner's notebook stores, as folio finds them: ~/<host>/<owner>/notebooks beside
# the clones, ~/notes/<owner>/notebooks in its layout by role; folio marks each one.
STORE_PATTERN = "*/{owner}/notebooks"
# Most pull requests read per GitHub query.
SEARCH_LIMIT = 100
# memo's todo.sh owns the TODO.md format; this reads, as its check does: the
# marker on the first line, "## " headings (a goal each, or a section of the former
# format), "- [ ] " open items, those starting "? " (a question) or "! " (an action)
# waiting on the user wherever they are, and their detail lines indented by two spaces.
TODO_MARKER = "<!-- managed by /todo -->"
TODO_USER_PREFIXES = ("? ", "! ")
TODO_OPEN_ITEM = "- [ ] "
TODO_DETAIL_INDENT = "  "
TODO_FILE = "TODO.md"  # a notebook's
# The heading of a TODO.md's tasks that serve no goal, last.
UPKEEP = "Upkeep"
# The sections of the former TODO.md format, which has no goals, shown as such until
# converted (/todo goals); to delete once every TODO.md is.
OLD_TODO_SECTIONS = {"You", "Now", "Next", "Later"}
# Items shown on the overview; the rest are counted, for /triage.
WAITS_ON_YOU_SHOWN = 5
DEPENDABOT = "dependabot"  # in its login: dependabot[bot], app/dependabot
PROPOSALS_GROUP = "## Knowledge proposals, waiting for your decision"
# " → <answer>" right after the end of an item's text (its final punctuation or due
# date), on its last line.
TODO_ANSWER = re.compile(r"([.?!]|(?:^|\s)due\s+\d{4}-\d{2}(-\d{2})?)\s+→\s+\S")

# A due date ending an item's line or a goal's heading (on a question or action,
# before the user's answer).
DUE = re.compile(r"(?:^|\s)due\s+(\d{4}-\d{2})(-\d{2})?\.?\s*(?:→.*)?$")
# A goal's note link, after its name in its heading: " · [[<note>]]".
GOAL_NOTE = re.compile(r"\s+·\s+\[\[[^]]*\]\]")


def parse_due(text: str) -> tuple[str, date | None]:
    """(text without its due date and final period, the date); a month is its 1st."""
    match = DUE.search(text)
    day = None
    if match:
        try:
            day = date.fromisoformat(match[1] + (match[2] or "-01"))
            text = text[: match.start()]
        except ValueError:
            pass  # memo's check reports it
    return text.rstrip(" ."), day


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
    goal: str = ""  # a TODO.md item's: the goal it blocks, if any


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


@dataclass(frozen=True)
class OpenItem:
    section: str  # its "## " heading
    title: str  # its own line after "- [ ] "
    text: str  # the title, detail lines folded in
    line: int
    last_line: str  # its last line in the file: the title's, or a detail line's

    def is_answered(self) -> bool:
        """The user wrote an answer after its text: it waits on Claude."""
        return bool(TODO_ANSWER.search(self.last_line))

    def is_on_user(self) -> bool:
        """A question or an action, unanswered: it waits on the user."""
        return self.title.startswith(TODO_USER_PREFIXES) and not self.is_answered()


def read_todo(todo_file: Path) -> tuple[list[str], list[OpenItem]]:
    """The "## " headings, in order, and the open items of a TODO.md managed by /todo;
    none for any other file."""
    return parse_todo(todo_file.read_text(encoding="utf-8"))


def parse_todo(text: str) -> tuple[list[str], list[OpenItem]]:
    """read_todo's, from a TODO.md's text."""
    lines = text.splitlines()
    if not lines or lines[0] != TODO_MARKER:
        return [], []
    headings: list[str] = []
    items: list[OpenItem] = []
    section, is_in_open_item = "", False
    for number, line in enumerate(lines, 1):
        if line.startswith("## "):
            section, is_in_open_item = line[3:].strip(), False
            headings.append(section)
        elif line.startswith("- ["):
            is_in_open_item = line.startswith(TODO_OPEN_ITEM)
            if is_in_open_item:
                text = line.removeprefix(TODO_OPEN_ITEM).strip()
                items.append(OpenItem(section, text, text, number, text))
        elif is_in_open_item and line.startswith(TODO_DETAIL_INDENT) and line.strip():
            detail = line.strip()
            items[-1] = replace(
                items[-1], text=f"{items[-1].text} {detail}", last_line=detail
            )
    return headings, items


def list_goals(headings: list[str]) -> list[str] | None:
    """A TODO.md's goals: its headings but Upkeep; None in the former format (every
    heading one of its sections: a goal may be named so)."""
    if headings and set(headings) <= OLD_TODO_SECTIONS:
        return None
    return [heading for heading in headings if heading != UPKEEP]


def parse_goal(heading: str) -> tuple[str, date | None]:
    """A goal's (name, due date): its heading without its note link and date."""
    return parse_due(GOAL_NOTE.sub("", heading))


def strip_goal_title(heading: str) -> str:
    """A goal's name: its heading without its note link and due date."""
    return parse_goal(heading)[0]


def strip_answer(title: str) -> str:
    """An item's line without the user's answer after its text, if any."""
    match = TODO_ANSWER.search(title)
    return title[: match.end(1)] if match else title


def read_user_group(label: str, todo_file: Path) -> Group | None:
    """The unanswered questions and actions of one TODO.md as a group, questions first,
    each with the goal it blocks; None for no file or no item."""
    try:
        headings, items = read_todo(todo_file)
    except FileNotFoundError:
        return None  # a notebook without a TODO.md
    except (OSError, UnicodeDecodeError) as error:
        return Group("", note=f"not read: {todo_file}: {error}")
    goals = set(list_goals(headings) or [])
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
                goal=strip_goal_title(item.section) if item.section in goals else "",
            )
            for item in on_user
        ],
        project=label,
    )


def find_stores(owner: str) -> list[Path]:
    """The owner's notebook stores, in either layout."""
    pattern = STORE_PATTERN.format(owner=owner)
    return [
        marker.parent
        for marker in sorted(Path.home().glob(f"{pattern}/{STORE_MARKER}"))
    ]


def no_store(owner: str) -> str:
    """Why the owner has no store: a `not set up` note."""
    return f"not set up: no notebook store at ~/{STORE_PATTERN.format(owner=owner)}"


def find_notebooks(owner: str, stores: list[Path]) -> dict[str, Path]:
    """The owner's projects' notebooks, by name: its stores' (mid-move, a name in two,
    the first's), then its clones' own (local_notebooks leaves out a store's name)."""
    notebooks: dict[str, Path] = {}
    for store in stores:
        for marker in sorted(store.glob(f"*/{NOTEBOOK_MARKER}")):
            notebooks.setdefault(marker.parent.name, marker.parent)
    return notebooks | local_notebooks(owner, stores)


def read_store_groups(owners: list[str]) -> list[Group]:
    """The questions and actions of the TODO.md of every notebook of the owners."""
    groups = []
    for owner in owners:
        stores = find_stores(owner)
        if not stores:
            groups.append(Group("", note=no_store(owner)))
        for name, notebook in find_notebooks(owner, stores).items():
            if group := read_user_group(f"{owner}/{name}", notebook / TODO_FILE):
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
    # The machine's open dream proposals, described ("" none); None: a repository's.
    proposals: str | None = None


def read_waiting(root: Path | None, names: set[str]) -> Waiting:
    """What waits on the user, on the machine or in root's repository (names)."""
    login = os.environ.get("DEBRIEF_USER_LOGIN", "").strip()
    go_repositories = read_setting("DEBRIEF_GO_REPOSITORIES")
    owners = read_setting("DEBRIEF_OWNERS")
    waiting = Waiting(proposals=None if root else describe_open_proposals())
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
    """The Detail's Waiting on you section: every group, every item."""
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
                for item in group.items
            ]
        lines.append("## Questions and actions in the notebooks")
        for group in waiting.todo_files:
            lines += [group.heading] if group.heading else []
            lines += [f"- {group.note}"] if group.note else []
            lines += [f"- {item.text}" for item in group.items]
    if waiting.proposals is not None:
        lines.append(PROPOSALS_GROUP)
    if waiting.proposals:
        lines.append(f"- {waiting.proposals}: {DREAM_COMMAND}")
    return lines


def pull_request_items(group: Group) -> list[str]:
    """A group's items, "<text> · your <what it waits for> · <link>"; a repository's
    Dependabot pull requests as one, in the place of the first."""
    dependabot: dict[str, list[Item]] = {}  # by repository, in order
    lines: list[Item | list[Item]] = []
    for item in group.items:
        if DEPENDABOT not in item.author:
            lines.append(item)
        elif item.repository in dependabot:
            dependabot[item.repository].append(item)
        else:
            lines.append(dependabot.setdefault(item.repository, [item]))
    texts_and_links = [
        (line.text, line.link)
        if isinstance(line, Item)
        else (line[0].text, line[0].link)
        if len(line) == 1
        else (
            (
                f"{line[0].repository}: {len(line)} Dependabot pull requests"
                f" ({', '.join(f'#{item.number}' for item in line)})"
            ),
            f"https://github.com/{line[0].repository}/pulls/app%2Fdependabot",
        )
        for line in lines
    ]
    return [
        f"{text} · your {group.waits_for} · {link}" for text, link in texts_and_links
    ]


def order_items(waiting: Waiting, order: list[str]) -> tuple[list[str], int]:
    """Every item, "<text> · <link>", in /triage's order, and how many block a goal:
    those first (questions first, the projects' in <order> (<owner>/<name>), then the
    others'), then the pull requests by group ("<text> · your <what it waits for> ·
    <link>"), the open proposals, the other questions and actions."""
    rank = {name: index for index, name in enumerate(order)}
    files = sorted(
        (group for group in waiting.todo_files if group.items),
        key=lambda group: (rank.get(group.project, len(rank)), group.project),
    )
    todo_items = sorted(  # stable: the projects' order within questions, then actions
        ((group, item) for group in files for item in group.items),
        key=lambda pair: not pair[1].text.startswith("?"),
    )
    blocking = [
        f"{item.text} · {group.project} › {item.goal} · {shorten_home(item.link)}"
        for group, item in todo_items
        if item.goal
    ]
    others = [
        item for group in waiting.pull_requests for item in pull_request_items(group)
    ]
    if waiting.proposals:
        others.append(f"Knowledge proposals: {waiting.proposals} · {DREAM_COMMAND}")
    others += [
        f"{item.text} · {shorten_home(item.link)}"
        for _, item in todo_items
        if not item.goal
    ]
    return blocking + others, len(blocking)


def list_unread_notes(waiting: Waiting) -> list[str]:
    """The groups not set up, not read or incomplete, each said once."""
    notes = [group.note for group in waiting.pull_requests + waiting.todo_files]
    notes += [waiting.note, waiting.pull_request_note]
    return list(dict.fromkeys(note for note in notes if note))


def render_needs_you(waiting: Waiting, order: list[str]) -> list[str]:
    """/triage's list: every item, numbered, then one line naming the groups not set
    up, not read or incomplete."""
    items, _ = order_items(waiting, order)
    lines = ["# Needs you"]
    lines += [f"{number}. {item}" for number, item in enumerate(items, 1)]
    lines += [] if items else ["Nothing waits on you."]
    if unread := list_unread_notes(waiting):
        lines.append(f"- {'; '.join(unread)}: `/debrief detail`")
    return lines


def render_waits_on_you(waiting: Waiting, order: list[str]) -> list[str]:
    """The overview's: the first items blocking a goal, numbered as /triage numbers
    them, the rest counted, then the groups not set up, not read or incomplete."""
    items, blocking = order_items(waiting, order)
    shown = min(blocking, WAITS_ON_YOU_SHOWN)
    lines = ["# Waits on you"]
    lines += [f"{number}. {item}" for number, item in enumerate(items[:shown], 1)]
    if not items:
        lines.append("Nothing waits on you.")
    elif not shown:
        lines.append("Nothing blocks a goal.")
    if len(items) > shown:
        lines.append(f"… and {len(items) - shown} more: `/triage`")
    if unread := list_unread_notes(waiting):
        lines.append(f"- {'; '.join(unread)}: `/debrief detail`")
    return lines
