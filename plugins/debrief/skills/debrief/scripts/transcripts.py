"""Claude Code transcripts as Done and Projects read them: one rule for a session of work."""

import json
from collections.abc import Iterable
from datetime import datetime, timedelta
from pathlib import Path

from repositories import TRANSCRIPTS_DIR, find_repo_root

SHORT_SESSION = timedelta(minutes=2)
# The marker a typed prompt's line holds: lines without it are not parsed.
HUMAN_MARKER = '"human"'


def parse_timestamp(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone()


def read_records(path: Path) -> Iterable[dict]:
    """A transcript's records; a line being written right now is skipped."""
    with path.open(encoding="utf-8", errors="replace") as transcript:
        for line in transcript:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict):
                yield record


def is_typed_prompt(record: dict) -> bool:
    """A prompt the user typed (ARCHITECTURE.md, Typed prompts): a user record, or one
    queued while Claude worked, from a human; not a `claude -p` run's."""
    if record.get("type") == "attachment":
        record = record.get("attachment") or {}
        if record.get("type") != "queued_command":
            return False
    elif record.get("type") != "user" or record.get("promptSource") == "sdk":
        return False
    return (record.get("origin") or {}).get("kind") == "human"


def typed_content(record: dict) -> str | list:
    """A typed prompt's content: a string, or blocks (text beside an image)."""
    if record.get("type") == "attachment":
        return record["attachment"].get("prompt", "")
    return (record.get("message") or {}).get("content", "")


def is_work(is_typed_into: bool, start: datetime, end: datetime) -> bool:
    """A session of work: typed into, and SHORT_SESSION or longer (`claude -p` runs and
    quick probes are not)."""
    return is_typed_into and end - start >= SHORT_SESSION


def read_start(path: Path, clones: set[Path]) -> tuple[Path, datetime] | None:
    """(its clone, its first record's time) when typed into in one of clones; else None.

    Reads up to its first typed prompt only: the end is the transcript's last write."""
    root, start = None, None
    with path.open(encoding="utf-8", errors="replace") as transcript:
        for line in transcript:
            is_needed = (
                start is None
                or (root is None and '"cwd"' in line)
                or (root is not None and HUMAN_MARKER in line)
            )
            if not is_needed:  # most lines: tool calls and results, left unparsed
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict):
                continue
            if start is None and record.get("timestamp"):
                start = parse_timestamp(record["timestamp"])
            if root is None and record.get("cwd"):
                root = find_repo_root(record["cwd"])
                if root not in clones:
                    return None  # another folder's session: read no further
            if root and start and HUMAN_MARKER in line and is_typed_prompt(record):
                return root, start
    return None


def latest_work(clones: set[Path], since: datetime) -> dict[Path, datetime]:
    """Each clone's latest session of work (worktrees included), from transcripts
    written since: its last write."""
    written = []
    for path in TRANSCRIPTS_DIR.glob("*/*.jsonl"):
        try:
            moment = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
        except FileNotFoundError:
            continue  # deleted since the glob (Claude Code's cleanup)
        if moment >= since:
            written.append((moment, path))
    latest: dict[Path, datetime] = {}
    for end, path in sorted(written, reverse=True):  # newest first: one per clone
        try:
            started = read_start(path, clones - latest.keys())
        except OSError:
            continue  # gone since
        if started and is_work(True, started[1], end):
            latest[started[0]] = end
    return latest
