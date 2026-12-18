"""Claude Code transcripts as Done and Projects read them: one rule for a session of work."""

import json
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path

from repositories import TRANSCRIPTS_DIR, find_repo_root

SHORT_SESSION = timedelta(minutes=2)
# Bytes read first from a transcript's end for its last work, and how that grows.
TAIL_BYTES, TAIL_GROWTH = 64 * 1024, 4
# A prompt's origins (ARCHITECTURE.md, Typed prompts): typed by the user, or
# relayed, sent by another Claude session (a task from ~/ops).
TYPED, RELAYED = "human", "peer"
# The markers a prompt's line holds (its origin's kind): lines without one are not
# parsed.
TYPED_MARKER, RELAYED_MARKER = '"human"', '"peer"'


# A week, as Done's `week` counts it: today and the days before.
WEEK_DAYS = 7


def local_midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time()).astimezone()


def week_start(today: date) -> date:
    """The first day of the week ending today."""
    return today - timedelta(days=WEEK_DAYS - 1)


def parse_timestamp(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone()


def parse_record(line: str) -> dict | None:
    """A transcript line's record; None for a line being written right now."""
    try:
        record = json.loads(line)
    except json.JSONDecodeError:
        return None
    return record if isinstance(record, dict) else None


def read_records(path: Path) -> Iterable[dict]:
    """A transcript's records."""
    with path.open(encoding="utf-8", errors="replace") as transcript:
        for line in transcript:
            if (record := parse_record(line)) is not None:
                yield record


def written_since(since: datetime) -> list[tuple[datetime, Path]]:
    """Every transcript last written since, with that time."""
    written = []
    for path in TRANSCRIPTS_DIR.glob("*/*.jsonl"):
        try:
            moment = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
        except FileNotFoundError:
            continue  # deleted since the glob (Claude Code's cleanup)
        if moment >= since:
            written.append((moment, path))
    return written


def find_transcript(session_id: str) -> Path | None:
    """The session's transcript, or None if nothing was written yet."""
    return next(TRANSCRIPTS_DIR.glob(f"*/{session_id}.jsonl"), None)


def prompt_origin(record: dict) -> str | None:
    """TYPED or RELAYED for a prompt (ARCHITECTURE.md, Typed prompts, relayed ones
    included): a user record, or one queued while Claude worked; not a `claude -p`
    run's. None for any other record."""
    if record.get("type") == "attachment":
        record = record.get("attachment") or {}
        if record.get("type") != "queued_command":
            return None
    elif record.get("type") != "user" or record.get("promptSource") == "sdk":
        return None
    origin = record.get("origin") or {}
    match origin.get("kind"):
        case "human":
            return TYPED
        case "peer" if ":" in str(origin.get("from", "")):  # a session's address
            return RELAYED
    return None


def prompt_content(record: dict) -> str | list:
    """A prompt's content: a string, or blocks (text beside an image); a relayed
    one's message without its wrapper, when its origin carries it."""
    if record.get("type") == "attachment":
        record = record["attachment"]
        content = record.get("prompt", "")
    else:
        content = (record.get("message") or {}).get("content", "")
    return (record.get("origin") or {}).get("body") or content


def is_work(start: datetime, end: datetime) -> bool:
    """A session prompted (the caller checks) is work when SHORT_SESSION or longer:
    a quick probe is not."""
    return end - start >= SHORT_SESSION


def read_start(path: Path, clones: set[Path]) -> tuple[Path, datetime] | None:
    """(its clone, its first record's time) when prompted in one of clones; else None.

    Reads up to its first prompt only: the end is read apart (read_last_work)."""
    root, start, is_prompted = None, None, False
    with path.open(encoding="utf-8", errors="replace") as transcript:
        for line in transcript:
            is_needed = (
                start is None
                or (root is None and '"cwd"' in line)
                or (
                    not is_prompted and (TYPED_MARKER in line or RELAYED_MARKER in line)
                )
            )
            if not is_needed:  # most lines: tool calls and results, left unparsed
                continue
            record = parse_record(line)
            if record is None:
                continue
            if start is None and record.get("timestamp"):
                start = parse_timestamp(record["timestamp"])
            if root is None and record.get("cwd"):
                # A worktree since removed: its clone, when it was inside one.
                root = find_repo_root(record["cwd"]) or max(  # the deepest clone
                    (c for c in clones if Path(record["cwd"]).is_relative_to(c)),
                    key=lambda clone: len(clone.parts),
                    default=None,
                )
                if root not in clones:
                    return None  # another folder's session: read no further
            is_prompted = is_prompted or prompt_origin(record) is not None
            if root and start and is_prompted:
                return root, start
    return None


def is_work_record(record: dict) -> bool:
    """A record of the session's own work: a prompt or a reply. Not a title, nor what
    opening or closing a session appends (most of it untimed)."""
    return (
        "timestamp" in record
        and not record.get("isSidechain")
        and (record.get("type") == "assistant" or prompt_origin(record) is not None)
    )


def read_last_work(path: Path) -> datetime | None:
    """The time of a transcript's last prompt or reply, None if it has none; read from
    its end, TAIL_BYTES first, growing until one is found."""
    with path.open("rb") as transcript:
        size = transcript.seek(0, 2)
        tail = TAIL_BYTES
        while True:
            start = max(0, size - tail)
            transcript.seek(start)
            lines = transcript.read(size - start).decode(errors="replace").splitlines()
            if start:
                lines = lines[1:]  # cut mid-line
            for line in reversed(lines):
                record = parse_record(line)
                if record is not None and is_work_record(record):
                    return parse_timestamp(record["timestamp"])
            if not start:
                return None
            tail *= TAIL_GROWTH


def latest_work(clones: set[Path], since: datetime) -> dict[Path, datetime]:
    """Each clone's latest session of work (worktrees included), from transcripts
    written since: its last prompt or reply, since too (opening an old session
    rewrites its transcript, not its work)."""
    latest: dict[Path, datetime] = {}
    for written, path in sorted(written_since(since), reverse=True):
        # A transcript's work ends at its last write or before: only clones whose
        # latest is older can gain from it, and fewer with each older transcript.
        waiting = {c for c in clones if c not in latest or latest[c] < written}
        if not waiting:
            break
        try:
            started = read_start(path, waiting)
            end = read_last_work(path) if started else None
        except OSError:
            continue  # gone since
        if started and end and end >= since and is_work(started[1], end):
            clone = started[0]
            latest[clone] = max(latest.get(clone, end), end)
    return latest
