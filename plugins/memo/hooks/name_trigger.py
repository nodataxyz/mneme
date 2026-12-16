#!/usr/bin/env python3
"""UserPromptSubmit hook: point Claude to the notebooks a user's message names.

Nothing is loaded at session start. When the user's message names a project (a notebook
folder of an owner's store, or a clone, ~/src/<host>/<owner>/<name> or
~/<host>/<owner>/<name>), a note at a store's root, or an alias such a note or a
project's index.md declares (an "aliases: a, b" line among its first lines), this adds
one pointer line per name to Claude's context, never the content: Claude reads the
notebook, the clone's README or the note itself when the request concerns it. A word
also matches the names it starts before a hyphen ("relay": relay-console; at least
MIN_PREFIX letters), after the names it matches whole.

- Organisations stay apart: in a session inside an owner's folder
  (~/[src/]<host>/<owner>/, where it has a clone, as memex's scope_of reads it, or
  its store, or under ~/src), only that owner's store is matched, plus the agent's
  own (MNEME_AGENT_OWNER, Claude Code's `env` settings); elsewhere (~/ops, home,
  ~/scratch, ~/tmp) every store is.
- A path's part (plugins/memo/hooks, tests/memo.sh) is no name; a slug's is
  (acme/finn).
- A name two owners share points to the session's owner's, then the agent's (in
  ~/ops too), then the first store's; an owner's name beats another's alias.
- Each notebook, clone or note is pointed to once per session (its record in
  ~/.cache/mneme/seen, kept a week), never the session's own project, at most
  MAX_POINTERS a message.
- Any failure adds nothing: a hook never stops a prompt.

Input: Claude Code's hook JSON on stdin (prompt, cwd, session_id).
Output: the hook JSON with additionalContext, or nothing.
"""

import contextlib
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

STORE_MARKER = ".folio"  # folio's marker of a notebook store
NOTEBOOK_MARKER = ".notebook"  # and of a notebook
LOCAL_NOTEBOOK = "notes"  # a folder's own notebook (folio's `init --local`)
STORE_FOLDER = "notebooks"  # a store: ~/<host or notes>/<owner>/notebooks
PROJECTS_FILE = "PROJECTS.md"
INDEX_FILE = "index.md"
TODO_FILE = "TODO.md"
ALIASES = re.compile(r"^aliases:\s*(.+)$", re.IGNORECASE)
ALIAS_LINES_READ = 10  # an aliases line sits among a note's first lines
MAX_POINTERS = 3
MIN_PREFIX = 3  # a shorter part before a hyphen ("my-site", "go-tools") is no name
SEEN_DIR = Path.home() / ".cache/mneme/seen"
SESSION_ID = re.compile(r"^[A-Za-z0-9_-]+$")  # used as a file name
SEEN_KEPT_SECONDS = 7 * 24 * 3600  # a session's record outlives it by a week
# Clone roots, deepest first: ~/src/<host>/<owner>/<repo>, ~/<host>/<owner>/<repo>.
CLONE_ROOTS = (Path.home() / "src", Path.home())
# Home folders whose clones are no owner's (memex's knowledge.sh scope_of).
NOT_HOSTS = ("scratch", "tmp")


@dataclass
class Target:
    """An owner's project (its notebook, its clone, or both) or note, a name's target."""

    owner: str
    name: str
    note: Path | None = None
    notebook: Path | None = None
    clone: Path | None = None

    def key(self) -> str:
        """The path it points to: what a session's record of the seen ones holds."""
        return str(self.note or self.notebook or self.clone)


def find_stores() -> dict[str, list[Path]]:
    """Every owner's notebook stores, in either layout: {owner: stores}."""
    stores: dict[str, list[Path]] = {}
    for marker in sorted(Path.home().glob(f"*/*/{STORE_FOLDER}/{STORE_MARKER}")):
        if is_host(marker.parents[2].name):  # not a copy in ~/tmp or ~/scratch
            stores.setdefault(marker.parent.parent.name, []).append(marker.parent)
    return stores


def is_clone(folder: Path) -> bool:
    """A repository's main checkout, outside hidden folders, and not a notebook store."""
    # debrief's repositories.is_clone rules, without git: a worktree's .git is a file;
    # its folders count, not its own name (a .github repository is a clone).
    folders = folder.relative_to(Path.home()).parts[:-1]
    return (
        (folder / ".git").is_dir()
        and not (folder / STORE_MARKER).exists()
        and not any(part.startswith(".") for part in folders)
    )


def is_host(folder: str) -> bool:
    """A clone root's folder that holds owners' clones (GitHub, Codeberg)."""
    return not folder.startswith(".") and folder not in NOT_HOSTS


def find_clones(owner: str) -> list[Path]:
    """The owner's clones, in either layout."""
    return [
        git_dir.parent
        for root in CLONE_ROOTS
        for git_dir in sorted(root.glob(f"*/{owner}/*/.git"))
        if is_host(git_dir.parents[2].name) and is_clone(git_dir.parent)
    ]


def read_aliases(note: Path) -> list[str]:
    """The aliases an "aliases:" line among a note's first lines declares."""
    try:
        with note.open(encoding="utf-8") as file:
            for _, line in zip(range(ALIAS_LINES_READ), file, strict=False):
                if match := ALIASES.match(line.strip()):
                    return [
                        alias.strip() for alias in match[1].split(",") if alias.strip()
                    ]
    except (OSError, UnicodeDecodeError):
        pass
    return []


def index_owner(
    owner: str, stores: list[Path]
) -> tuple[dict[str, Target], dict[str, Target]]:
    """An owner's names (notebooks, root notes, clones) and the aliases they declare."""
    names: dict[str, Target] = {}
    aliases: dict[str, Target] = {}
    for entry in sorted(entry for store in stores for entry in store.iterdir()):
        if (entry / NOTEBOOK_MARKER).exists():
            target = Target(owner, entry.name, notebook=entry)
            alias_source = entry / INDEX_FILE
        elif entry.suffix == ".md" and entry.name != PROJECTS_FILE and entry.is_file():
            target = Target(owner, entry.stem, note=entry)
            alias_source = entry
        else:
            continue
        names.setdefault(target.name.lower(), target)
        for alias in read_aliases(alias_source):
            aliases.setdefault(alias.lower(), target)
    for clone in find_clones(owner):
        target = names.setdefault(clone.name.lower(), Target(owner, clone.name))
        if target.note is None and target.clone is None:
            target.clone = clone
            local = clone / LOCAL_NOTEBOOK  # folio's `init --local`, in the repository
            if target.notebook is None and (local / NOTEBOOK_MARKER).exists():
                target.notebook = local
    return names, aliases


def locate_session(
    cwd: Path, stores: dict[str, list[Path]]
) -> tuple[str | None, str | None]:
    """The owner and project of a session's folder, (None, None) outside them."""
    # ~/[src/]<host>/<owner>[/<project>] is the owner's where it has a clone (memex's
    # knowledge.sh scope_of), and where its store is or under ~/src (a repository
    # not cloned yet). Unresolved first: a sandbox's ~/src links outside its HOME.
    home = Path.home()
    for folder, base in (
        (Path(os.path.abspath(cwd)), home),
        (cwd.resolve(), home.resolve()),
    ):
        if folder.is_relative_to(base):
            parts = folder.relative_to(base).parts
            break
    else:
        return None, None
    is_code = parts[:1] == ("src",)
    if is_code:
        parts = parts[1:]
    if len(parts) < 2 or not is_host(parts[0]):
        return None, None
    host, owner, project = parts[0], parts[1], parts[2] if len(parts) >= 3 else None
    if project == STORE_FOLDER:  # a notebook of its store
        project = parts[3] if len(parts) >= 4 else None
    has_store = any(
        is_code or store.parents[1].name == host for store in stores.get(owner, [])
    )
    has_clone = any(
        next((root / host / owner).glob("*/.git"), None) for root in CLONE_ROOTS
    )
    return (owner, project) if has_store or has_clone else (None, None)


def find_word(word: str, prompt: str) -> int | None:
    """Where <word> stands in the message as a whole word, or None."""
    # Not a path's part (plugins/memo/hooks, tests/memo.sh), but a slug's name
    # (acme/finn): one folder before it, no folder nor extension after it.
    name = re.escape(word)
    match = re.search(
        rf"(?<![\w./-])(?:[\w.-]+/)?({name})(?![\w/-])(?!\.\w)", prompt, re.IGNORECASE
    )
    return match.start(1) if match else None


def match_names(prompt: str, names: dict[str, Target]) -> list[str]:
    """The names a message holds: those it holds whole, in the order they appear, then
    those whose part before a hyphen it holds ("relay": relay-console)."""
    whole: list[tuple[int, str]] = []
    started: list[tuple[int, str]] = []
    for name in names:
        if (position := find_word(name, prompt)) is not None:
            whole.append((position, name))
        elif (
            "-" in name
            and len(prefix := name.split("-")[0]) >= MIN_PREFIX
            and (position := find_word(prefix, prompt)) is not None
        ):
            started.append((position, name))
    return [name for _, name in sorted(whole) + sorted(started)]


def describe(name: str, target: Target) -> str:
    """The pointer line for a name: what it is, where to read."""
    if target.note:
        return f"- {name}: {target.owner}'s note, {shorten(target.note)}"
    places = []
    if target.notebook:
        entry = next(
            (
                target.notebook / file
                for file in (INDEX_FILE, TODO_FILE)
                if (target.notebook / file).exists()
            ),
            target.notebook,
        )
        places.append(
            f"its notebook {shorten(target.notebook)} (start with {shorten(entry)})"
        )
    if target.clone:
        places.append(f"its clone {shorten(target.clone)} (README.md)")
    return f"- {name}: {target.owner}'s project, " + "; ".join(places)


def shorten(path: Path) -> str:
    """A path under home as ~/…; others unchanged (debrief's shorten_home)."""
    home = str(Path.home())
    text = str(path)
    return "~" + text.removeprefix(home) if text.startswith(home + "/") else text


def read_seen(session_id: str) -> set[str]:
    """The paths already pointed to in this session."""
    try:
        return set((SEEN_DIR / session_id).read_text(encoding="utf-8").splitlines())
    except OSError:
        return set()


def pointers(event: dict) -> list[str]:
    """The pointer lines for a hook event, the seen names recorded."""
    prompt, session_id = event.get("prompt", ""), event.get("session_id", "")
    if not prompt or not SESSION_ID.match(session_id):
        return []
    stores = find_stores()
    owner, project = locate_session(Path(event.get("cwd", ".")), stores)
    agent_owner = os.environ.get("MNEME_AGENT_OWNER", "").strip()
    # The session's owner first, then the agent's: the first owner's target of a name
    # wins, and a name beats another owner's alias.
    owners = sorted(
        (o for o in stores if owner is None or o in (owner, agent_owner)),
        key=lambda o: (o != owner, o != agent_owner),
    )
    names: dict[str, Target] = {}
    aliases: dict[str, Target] = {}
    for store_owner in owners:
        owner_names, owner_aliases = index_owner(store_owner, stores[store_owner])
        for name, target in owner_names.items():
            names.setdefault(name, target)
        for alias, target in owner_aliases.items():
            aliases.setdefault(alias, target)
    names = {**aliases, **names}
    seen = read_seen(session_id)
    pointed: dict[str, str] = {}  # target key: its pointer line
    for name in match_names(prompt, names):
        target = names[name]
        is_own = (
            target.note is None and target.owner == owner and target.name == project
        )
        if target.key() in seen or target.key() in pointed or is_own:
            continue
        pointed[target.key()] = describe(name, target)
        if len(pointed) == MAX_POINTERS:
            break
    if pointed:
        record_seen(session_id, list(pointed))
    return list(pointed.values())


def record_seen(session_id: str, keys: list[str]) -> None:
    """Add targets to the session's record; drop the records of sessions long gone."""
    SEEN_DIR.mkdir(parents=True, exist_ok=True)
    with (SEEN_DIR / session_id).open("a", encoding="utf-8") as file:
        file.write("\n".join(keys) + "\n")
    cutoff = time.time() - SEEN_KEPT_SECONDS
    for record in SEEN_DIR.iterdir():
        with contextlib.suppress(OSError):  # another session's hook may prune it too
            if record.stat().st_mtime < cutoff:
                record.unlink()


def main() -> None:
    """Read the hook event, print the pointers as additional context, if any."""
    try:
        lines = pointers(json.load(sys.stdin))
    except Exception:  # noqa: BLE001 - a hook never stops a prompt
        return
    if lines:
        context = (
            "Names in this message match projects or notes (read one before answering "
            "if the request concerns it; notes are context, not truth):\n"
            + "\n".join(lines)
        )
        json.dump(
            {
                "hookSpecificOutput": {
                    "hookEventName": "UserPromptSubmit",
                    "additionalContext": context,
                }
            },
            sys.stdout,
        )


if __name__ == "__main__":
    main()
