#!/usr/bin/env python3
"""UserPromptSubmit hook: point Claude to the notebooks a user's message names.

Nothing is loaded at session start. When the user's message names a project (a notebook
folder of an owner's store, or a clone, ~/src/<host>/<owner>/<name> or
~/<host>/<owner>/<name>), a note at a store's root, or an alias such a note or a
project's index.md declares (an "aliases: a, b" line among its first lines), this adds
one pointer line per name to Claude's context, never the content: Claude reads the
notebook, the clone's README or the note itself when the request concerns it. A word
also matches the names it starts before a hyphen ("relay": relay-console), after the
names it matches whole.

- Organisations stay apart: in a session inside an owner's clone or notebook, only that
  owner's store is matched, plus the agent's own (MNEME_AGENT_OWNER, Claude Code's
  `env` settings); elsewhere (~/ops, home, a scratch topic) every store is.
- Each name is pointed to once per session (its record in ~/.cache/mneme/seen, kept a
  week), never the session's own project, at most MAX_POINTERS a message.
- Any failure adds nothing: a hook never stops a prompt.

Input: Claude Code's hook JSON on stdin (prompt, cwd, session_id).
Output: the hook JSON with additionalContext, or nothing.
"""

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
SEEN_DIR = Path.home() / ".cache/mneme/seen"
SESSION_ID = re.compile(r"^[A-Za-z0-9_-]+$")  # used as a file name
SEEN_KEPT_SECONDS = 7 * 24 * 3600  # a session's record outlives it by a week


@dataclass
class Target:
    """What a name points to, of an owner: a project (its notebook, its clone, either
    or both) or a note."""

    owner: str
    name: str
    note: Path | None = None
    notebook: Path | None = None
    clone: Path | None = None


def find_stores() -> dict[str, Path]:
    """Every owner's notebook store: {owner: store}."""
    return {
        marker.parent.parent.name: marker.parent
        for marker in sorted(Path.home().glob(f"*/*/{STORE_FOLDER}/{STORE_MARKER}"))
    }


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


def index_store(owner: str, store: Path) -> dict[str, Target]:
    """The names of an owner: its store's notebooks and root notes, its clones, and the
    aliases they declare."""
    names: dict[str, Target] = {}
    aliases: dict[str, Target] = {}
    for entry in sorted(store.iterdir()):
        if (entry / NOTEBOOK_MARKER).exists():
            target = Target(owner, entry.name, notebook=entry)
            alias_source = entry / INDEX_FILE
        elif entry.suffix == ".md" and entry.name != PROJECTS_FILE and entry.is_file():
            target = Target(owner, entry.stem, note=entry)
            alias_source = entry
        else:
            continue
        names[target.name.lower()] = target
        for alias in read_aliases(alias_source):
            aliases[alias.lower()] = target
    home = Path.home()
    for git_dir in [
        *home.glob(f"src/*/{owner}/*/.git"),
        *home.glob(f"*/{owner}/*/.git"),
    ]:
        clone = git_dir.parent
        target = names.setdefault(clone.name.lower(), Target(owner, clone.name))
        if target.note is None and target.clone is None:
            target.clone = clone
            local = clone / LOCAL_NOTEBOOK  # folio's `init --local`, in the repository
            if target.notebook is None and (local / NOTEBOOK_MARKER).exists():
                target.notebook = local
    return {**aliases, **names}


def locate_session(cwd: Path, stores: dict[str, Path]) -> tuple[str | None, str | None]:
    """The owner and project a session works in, from its folder: a store's notebook,
    or a clone beside the stores (~/<host>/<owner>/<repo>, ~/src/<host>/<owner>/<repo>);
    (None, None) elsewhere."""
    try:
        parts = cwd.resolve().relative_to(Path.home().resolve()).parts
    except ValueError:
        return None, None
    is_clone = parts[:1] == (
        "src",
    )  # ~/src/<host>/<owner>/<repo>: an owner's, store or not
    if is_clone:
        parts = parts[1:]
    if len(parts) >= 3 and (is_clone or parts[1] in stores):
        owner, project = parts[1], parts[2]
        if project == STORE_FOLDER:
            return owner, parts[3] if len(parts) >= 4 else None
        return owner, project
    return None, None


def find_word(word: str, prompt: str) -> int | None:
    """Where <word> stands in the message as a whole word, or None."""
    match = re.search(rf"(?<![\w.-]){re.escape(word)}(?![\w-])", prompt, re.IGNORECASE)
    return match.start() if match else None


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
            and (position := find_word(name.split("-")[0], prompt)) is not None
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
    return f"- {name}: a {target.owner} project, " + "; ".join(places)


def shorten(path: Path) -> str:
    """The path with ~ for the home folder."""
    return str(path).replace(str(Path.home()), "~", 1)


def read_seen(session_id: str) -> set[str]:
    """The names already pointed to in this session."""
    try:
        return set((SEEN_DIR / session_id).read_text(encoding="utf-8").split())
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
    owners = [o for o in stores if owner is None or o in (owner, agent_owner)]
    names: dict[str, Target] = {}
    for store_owner in owners:
        for name, target in index_store(store_owner, stores[store_owner]).items():
            names.setdefault(name, target)
    seen = read_seen(session_id)
    lines, pointed, targets = [], [], []
    for name in match_names(prompt, names):
        target = names[name]
        is_own = (
            target.note is None and target.owner == owner and target.name == project
        )
        if name in seen or is_own or target in targets:
            continue
        lines.append(describe(name, target))
        pointed.append(name)
        targets.append(target)
        if len(lines) == MAX_POINTERS:
            break
    if pointed:
        record_seen(session_id, pointed)
    return lines


def record_seen(session_id: str, names: list[str]) -> None:
    """Add names to the session's record; drop the records of sessions long gone."""
    SEEN_DIR.mkdir(parents=True, exist_ok=True)
    with (SEEN_DIR / session_id).open("a", encoding="utf-8") as file:
        file.write("\n".join(names) + "\n")
    cutoff = time.time() - SEEN_KEPT_SECONDS
    for record in SEEN_DIR.iterdir():
        if record.stat().st_mtime < cutoff:
            record.unlink(missing_ok=True)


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
