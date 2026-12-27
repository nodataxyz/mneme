"""What memo's pointer hooks share (own_notebook.py at a session's start, name_trigger.py
on each message): how a notebook is described, which ones a session was already pointed
to, and the hook's output."""

import contextlib
import json
import re
import sys
import time
from pathlib import Path

from todo_format import TODO_FILE

INDEX_FILE = "index.md"
SEEN_DIR = Path.home() / ".cache/mneme/seen"
SEEN_KEPT_SECONDS = 7 * 24 * 3600  # a session's record outlives it by a week
SESSION_ID = re.compile(r"^[A-Za-z0-9_-]+$")  # used as a file name


def describe_notebook(notebook: Path) -> str:
    """A notebook's place and the file to start with: its index, else its tasks."""
    entry = next(
        (
            notebook / file
            for file in (INDEX_FILE, TODO_FILE)
            if (notebook / file).exists()
        ),
        notebook,
    )
    return f"notebook {shorten(notebook)} (start with {shorten(entry)})"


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


def print_context(event_name: str, context: str) -> None:
    """Print a hook's output: text added to Claude's context."""
    output = {"hookEventName": event_name, "additionalContext": context}
    json.dump({"hookSpecificOutput": output}, sys.stdout)
