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
  - The `You` items of each TODO.md managed by memo's `todo`, in the owners'
    notebook stores (~/*/<owner>/notebooks/<notebook>/TODO.md, a store being
    marked by folio's .folio), or the repository's own notebook (`folio
    --dir` in its clone); questions first; ticked and answered items are left
    out: they wait on Claude.
  - On the machine, open dream proposals in dixie's knowledge store
    (health.collect_open_proposals): they need no DEBRIEF_OWNERS.

A setting or store missing is a `not set up` line in its group; a source that
cannot be read, a `not read` line: neither is raised.
"""

import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

from health import collect_open_proposals, run_command

# An owner's notebook stores, as folio finds them: ~/<host>/<owner>/notebooks beside
# the clones, ~/notes/<owner>/notebooks in its layout by role; folio marks each one.
STORE_PATTERN = "*/{owner}/notebooks"
STORE_MARKER = ".folio"
# Most pull requests read per GitHub query.
SEARCH_LIMIT = 100
# memo's todo.sh owns the TODO.md format; this reads, as its check does: the
# marker on the first line, "## " sections, "- [ ] " open items under "You",
# and their detail lines indented by two spaces.
TODO_MARKER = "<!-- managed by /todo -->"
TODO_USER_SECTION = "You"
TODO_OPEN_ITEM = "- [ ] "
TODO_DETAIL_INDENT = "  "
# " → <answer>" right after the end of an item's text, on its last line.
TODO_ANSWER = re.compile(r"[.?!)]\s+→\s+\S")


def read_setting(name: str) -> list[str]:
    """The words of environment variable <name>; empty when unset."""
    return os.environ.get(name, "").split()


def flag_each(flag: str, values: list[str]) -> list[str]:
    """<flag> before each value: --owner a --owner b."""
    return [argument for value in values for argument in (flag, value)]


def search_pull_requests(*qualifiers: str) -> list[dict]:
    """Open pull requests matching gh search <qualifiers>; raise RuntimeError on failure."""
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


def format_pull_request(pull_request: dict) -> str:
    """One line: repository#number, title, author, draft mark, URL."""
    draft = " (draft)" if pull_request["isDraft"] else ""
    return (
        f"- {pull_request['repository']['nameWithOwner']}#{pull_request['number']}"
        f" {pull_request['title']} · by {pull_request['author']['login']}{draft}"
        f" · {pull_request['url']}"
    )


def collect_pull_request_groups(
    scope_qualifiers: list[str], login: str, go_repositories: list[str]
) -> list[str]:
    """The pull request groups, each pull request in the first that holds it."""
    approved = ["--draft=false", "--review", "approved", "--", "-base:staging"]
    # (heading, gh search qualifiers, or None when a setting it needs is missing)
    groups: list[tuple[str, list[str] | None]] = [
        (
            f"## Review requested from {login or 'you'}",
            [*scope_qualifiers, "--draft=false", "--review-requested", login]
            if login
            else None,
        ),
        ("## Approved, waiting for your merge", [*scope_qualifiers, *approved]),
        *(
            (f"## {repository}, waiting for your go", ["--repo", repository])
            for repository in go_repositories
        ),
    ]
    listed_urls: set[str] = set()
    lines: list[str] = []
    with ThreadPoolExecutor(max_workers=len(groups)) as pool:
        searches = [
            (
                heading,
                None
                if qualifiers is None
                else pool.submit(search_pull_requests, *qualifiers),
            )
            for heading, qualifiers in groups
        ]
        for heading, search in searches:
            lines.append(heading)
            if search is None:
                lines.append("- not set up: DEBRIEF_USER_LOGIN is not set")
                continue
            try:
                pull_requests = search.result()
            except (RuntimeError, OSError, json.JSONDecodeError) as error:
                lines.append(f"- not read: {error}")
                continue
            if len(pull_requests) >= SEARCH_LIMIT:
                lines.append(f"- incomplete: the first {SEARCH_LIMIT} only")
            for pull_request in pull_requests:
                if pull_request["url"] not in listed_urls:
                    listed_urls.add(pull_request["url"])
                    lines.append(format_pull_request(pull_request))
    return lines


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


def read_open_items(todo_file: Path) -> list[OpenItem]:
    """The open items of a TODO.md managed by /todo; none for any other file."""
    lines = todo_file.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != TODO_MARKER:
        return []
    items: list[OpenItem] = []
    section, is_in_open_item = "", False
    for number, line in enumerate(lines, 1):
        if line.startswith("## "):
            section, is_in_open_item = line[3:].strip(), False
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
    return items


def read_user_items(todo_file: Path) -> list[str]:
    """The unanswered open items of <todo_file>'s You section, one line each, questions first."""
    items = [
        item.text
        for item in read_open_items(todo_file)
        if item.section == TODO_USER_SECTION and not item.is_answered()
    ]
    return sorted(items, key=lambda item: not item.startswith("?"))


def format_user_items(label: str, todo_file: Path) -> list[str]:
    """The You items of one TODO.md under a `### <label>` heading; none: no lines."""
    try:
        items = read_user_items(todo_file)
    except FileNotFoundError:
        return []  # a notebook without a TODO.md
    except (OSError, UnicodeDecodeError) as error:
        return [f"- not read: {todo_file}: {error}"]
    if not items:
        return []
    return [f"### {label} · {todo_file}", *(f"- {item}" for item in items)]


def find_stores(owner: str) -> list[Path]:
    """The owner's notebook stores, in either layout."""
    pattern = STORE_PATTERN.format(owner=owner)
    return [
        marker.parent
        for marker in sorted(Path.home().glob(f"{pattern}/{STORE_MARKER}"))
    ]


def no_store(owner: str) -> str:
    """The line saying the owner has no store."""
    return f"- not set up: no notebook store at ~/{STORE_PATTERN.format(owner=owner)}"


def collect_store_items(owners: list[str]) -> list[str]:
    """The You items of every managed TODO.md in the owners' notebook stores."""
    lines = []
    for owner in owners:
        stores = find_stores(owner)
        if not stores:
            lines.append(no_store(owner))
        for store in stores:
            for todo_file in sorted(store.glob("*/TODO.md")):
                lines += format_user_items(
                    f"{owner}/{todo_file.parent.name}", todo_file
                )
    return lines


def collect_repository_items(root: Path) -> list[str]:
    """The You items of the TODO.md in the notebook of root's clone."""
    if not shutil.which("folio"):
        return ["- not set up: folio is not installed"]
    has_notebook, output, why = run_command(["folio", "--dir"], cwd=root)
    notebook = Path(output.strip())
    if not has_notebook or not notebook.is_absolute():
        return [
            f"- not set up: {why if not has_notebook else 'folio --dir printed no folder'}"
        ]
    # Labelled as the machine's report labels it: <owner>/<notebook>.
    return format_user_items(
        f"{root.parent.name}/{notebook.name}", notebook / "TODO.md"
    )


def owned_repositories(names: set[str], owners: list[str]) -> list[str]:
    """The names (lowercased owner/name) of the owners: a fork's upstream is a stranger's."""
    owner_names = {owner.lower() for owner in owners}
    return sorted(name for name in names if name.split("/")[0] in owner_names)


def collect_waiting(root: Path | None, names: set[str]) -> list[str]:
    """The Waiting on you section, of the machine or of root's repository (names)."""
    header = "# Waiting on you"
    login = os.environ.get("DEBRIEF_USER_LOGIN", "").strip()
    go_repositories = read_setting("DEBRIEF_GO_REPOSITORIES")
    owners = read_setting("DEBRIEF_OWNERS")
    proposal_lines = [] if root else collect_open_proposals()
    if not owners:
        return [header, "- not set up: DEBRIEF_OWNERS is not set", *proposal_lines]
    if root:
        owned = owned_repositories(names, owners)
        qualifiers = flag_each("--repo", owned)
        go_repositories = [name for name in go_repositories if name.lower() in owned]
        todo_lines = collect_repository_items(root)
    else:
        qualifiers = flag_each("--owner", owners)
        todo_lines = collect_store_items(owners)
    pull_request_lines = (
        collect_pull_request_groups(qualifiers, login, go_repositories)
        if qualifiers
        else ["- not set up: no GitHub remote of DEBRIEF_OWNERS"]
    )
    return [
        header,
        *pull_request_lines,
        "## You items in the notebooks",
        *todo_lines,
        *proposal_lines,
    ]
