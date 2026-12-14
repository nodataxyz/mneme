#!/usr/bin/env python3
"""Show a flagged spot of a transcript: the turns around one line, redacted and truncated.

For the retro skill's judging step only: the output is for reading, never for pasting
into a report. Usage: spot.py <file> <line> [width]
<file> is the `file` column of the records (relative to ~/.claude/projects).
"""

import json
import sys
from itertools import islice

from extract import TRANSCRIPTS, read_lines, redact, result_text


def text_of(content) -> str:
    """A message's text, tool calls and tool results on one line."""
    if isinstance(content, str):
        return content
    out = []
    for p in content or []:
        if p.get("type") == "text":
            out.append(p.get("text", ""))
        elif p.get("type") == "tool_use":
            out.append(f"[{p.get('name')}] {json.dumps(p.get('input'))}")
        elif p.get("type") == "tool_result":
            c = result_text(p.get("content"))
            out.append(f"[result{' ERROR' if p.get('is_error') else ''}] {c}")
    return " ".join(out)


def main() -> None:
    path, line = TRANSCRIPTS / sys.argv[1], int(sys.argv[2])
    width = int(sys.argv[3]) if len(sys.argv) > 3 else 220
    first = max(1, line - 6)
    window = islice(read_lines(path), first - 1, line + 8)
    for n, raw in enumerate(window, first):
        try:
            r = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(r, dict) or r.get("type") not in {"user", "assistant"}:
            continue
        t = text_of((r.get("message") or {}).get("content"))
        if not t.strip():
            continue
        who = r["type"]
        if who == "user" and (r.get("origin") or {}).get("kind") == "human":
            who = "HUMAN"
        print(f"{n:>6} {who:<9} {redact(t, width)}")


if __name__ == "__main__":
    main()
