#!/usr/bin/env python3
"""Extract per-session friction records from Claude Code transcripts.

Stage 1 of the retro skill. Reads transcripts only and writes two JSON-lines
files to --out: `sessions.jsonl`, one line per transcript, and `records.jsonl`,
one line per friction event. Never copies tool output or command text: a Bash
call becomes a command signature (`git push`), an error a category, an exit
code and a short fingerprint (hash) of its first line. The few inputs kept
(session titles, peer names) go through `redact`.
A cross-session message keeps its sender's name and time, never its body.

Usage: extract.py (--week YYYY-Www | --since YYYY-MM-DD --until YYYY-MM-DD)
                  --out DIR [--subagents] [--root DIR] [--exclude-session ID]
Records cover the period's events; a session's fields, the whole session.
Main transcripts only unless --subagents (subagents hold most of the bytes and
little of the friction). Files last modified before --since are not opened.
"""

import argparse
import hashlib
import json
import re
import shlex
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

HOME = str(Path.home())
TRANSCRIPTS = Path.home() / ".claude" / "projects"
CLONE_ROOTS = [Path.home() / "src", Path.home()]  # both layouts, as logbook's log
HOSTS = ("GitHub", "Forgejo", "Codeberg")
# dixie's clones moved from ~/<Host>/ to ~/src/<Host>/ on this day. A path in the
# old layout is stale after it, and only in a home with no ~/<Host>/ left.
LAYOUT_MOVE = datetime(2026, 12, 11, tzinfo=UTC)
OLD_LAYOUT_RE = re.compile(rf"(?:{re.escape(HOME)}|~)/(?:{'|'.join(HOSTS)})\b")
HAS_MOVED = not any((Path.home() / host).is_dir() for host in HOSTS)

# --- redaction ---------------------------------------------------------------

SECRET_PATTERNS = [
    r"gh[pousr]_[A-Za-z0-9]{20,}",
    r"github_pat_[A-Za-z0-9_]{20,}",
    r"sk-ant-[A-Za-z0-9_-]{10,}",
    r"sk-[A-Za-z0-9]{20,}",
    r"AKIA[0-9A-Z]{16}",
    r"xox[abposr]-[A-Za-z0-9-]{10,}",
    r"AGE-SECRET-KEY-[0-9A-Z]+",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z ]*PRIVATE KEY-----|$)",
    r"(?i:bearer)\s+[A-Za-z0-9._~+/=-]{8,}",
    r"\b(?i:password|passwd|pwd|token|secret|api[_-]?key|auth)\b(\s*[=:]\s*|\s+)['\"]?[^\s'\"]{4,}",
    r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)",  # user:pass@ in URLs
    r"\b[A-Fa-f0-9]{32,}\b",  # long hex: keys, digests
    r"\b[A-Za-z0-9+/]{40,}={0,2}",  # long base64
    r"[\w.+-]+@[\w-]+\.[\w.-]+",  # email addresses
]
SECRET_RE = re.compile("|".join(f"(?:{p})" for p in SECRET_PATTERNS))


def redact(text: str, limit: int) -> str:
    text = SECRET_RE.sub("<redacted>", text.replace(HOME, "~"))
    text = " ".join(text.split())
    return text[:limit] + ("…" if len(text) > limit else "")


def fingerprint(text: str) -> str:
    """Hash of an error's normalised first line: groups identical errors, reveals nothing."""
    lines = [
        ln
        for ln in text.splitlines()
        if ln.strip() and not re.match(r"^Exit code \d+\s*$", ln)
    ]
    first = lines[0] if lines else text.strip()[:20]
    norm = re.sub(r"\d+", "N", first.replace(HOME, "~"))[:120]
    return hashlib.sha1(norm.encode()).hexdigest()[:8]


# --- command signatures -------------------------------------------------------

SUBCOMMAND_TOOLS = {
    "git",
    "gh",
    "uv",
    "podman",
    "docker",
    "systemctl",
    "mise",
    "tmux",
    "npm",
    "cargo",
    "go",
    "pre-commit",
    "claude",
    "folio",
    "wkref",
    "make",
    "just",
    "hcloud",
    "tailscale",
    "sops",
    "journalctl",
    "opencode",
    "ruff",
    "ty",
    "uvx",
    "pnpm",
    "npx",
    "loginctl",
    "spawn",
}
TWO_LEVEL = {"gh"}  # gh pr view, gh issue list
WRAPPERS = {
    "sudo",
    "env",
    "time",
    "nohup",
    "setsid",
    "timeout",
    "command",
    "exec",
    "xargs",
    "nice",
}
OPERATORS = {"&&", "||", ";", "|", "&", "(", ")", ";;", "|&"}
SHELL_KEYWORDS = {
    "for",
    "while",
    "if",
    "until",
    "case",
    "do",
    "done",
    "then",
    "fi",
    "else",
    "elif",
    "esac",
    "{",
    "}",
}


def _strip_heredocs(cmd: str) -> str:
    out, term = [], None
    for line in cmd.splitlines():
        if term is not None:
            if line.strip() == term:
                term = None
            continue
        m = re.search(r"(?<!<)<<(?!<)-?\s*['\"]?([A-Za-z_]\w*)['\"]?", line)
        if m:
            term = m.group(1)
        out.append(line)
    return "\n".join(out)


def _segment_sig(tokens: list[str]) -> str | None:
    toks = list(tokens)
    while toks and (
        re.match(r"^\w+=", toks[0]) or toks[0] in WRAPPERS or toks[0] in {"!"}
    ):
        toks.pop(0)
        if toks and toks[0].startswith("-"):  # timeout 30, xargs -n1
            toks.pop(0)
        if toks and re.match(r"^\d+[smh]?$", toks[0]):
            toks.pop(0)
    if not toks:
        return None
    prog = toks[0]
    if prog in SHELL_KEYWORDS:
        return (
            "shell-" + prog if prog in {"for", "while", "if", "until", "case"} else None
        )
    if prog.startswith(("$", "`")) and "/" not in prog:
        return "var-cmd"
    prog = re.sub(
        r"^\$\{?\w+\}?/", "", prog
    )  # ${CLAUDE_SKILL_DIR}/scripts/x.sh -> scripts/x.sh
    name = prog.rsplit("/", 1)[-1]
    if not name or name.startswith("-"):
        return None
    if name == "cd":
        return "cd"
    if name in {"python", "python3", "bash", "sh", "node"} and len(toks) > 1:
        arg = toks[1]
        if arg in {"-c", "-I", "-"} or arg.startswith("-"):
            return f"{name} {arg}"
        return f"{name} {arg.rsplit('/', 1)[-1]}"
    rest = toks[1:]
    if name == "git":
        while len(rest) >= 2 and rest[0] in {"-C", "-c", "--git-dir", "--work-tree"}:
            rest = rest[2:]
    args = [t for t in rest if not t.startswith("-")]
    if name in SUBCOMMAND_TOOLS and args:
        depth = 2 if name in TWO_LEVEL and args[0] != "api" else 1
        return " ".join(
            [name, *[a for a in args[:depth] if re.match(r"^[\w:.-]+$", a)]]
        )
    return name


def _is_separator(token: str) -> bool:
    """A command separator: an operator, or a newline (alone or after `|`, `&&`, …)."""
    return token in OPERATORS or ("\n" in token and not token.strip("();<>|&\n"))


def command_sigs(cmd: str) -> list[str]:
    """Signatures of the commands of a Bash call, one per line or operator."""
    text = _strip_heredocs(cmd).replace("\\\n", " ")  # join continued lines
    try:
        # Newlines separate commands: lexed as punctuation, not whitespace.
        lex = shlex.shlex(text, posix=True, punctuation_chars="();<>|&\n")
        lex.whitespace_split = True
        lex.whitespace = " \t\r"
        lex.commenters = ""  # comments end at a newline, handled below
        tokens = list(lex)
    except ValueError:
        tokens = text.replace("&&", " ; ").replace("|", " ; ").split()
    sigs, seg, in_comment = [], [], False
    for tok in [*tokens, ";"]:
        if _is_separator(tok):
            s = _segment_sig(seg)
            if s and s != "cd" and (not sigs or sigs[-1] != s):
                sigs.append(s)
            seg, in_comment = [], False
        elif in_comment or tok.startswith("#"):
            in_comment = True
        else:
            seg.append(tok)
    return sigs or ["cd"]


# --- error categories ----------------------------------------------------------

ERROR_RULES = [
    (
        "permission_user_denied",
        r"doesn't want to proceed|^Denied by user|user rejected",
    ),
    ("permission_classifier_denied", r"denied by the Claude Code auto mode classifier"),
    ("permission_safety_denied", r"denied by a built-in Claude Code safety"),
    (
        "permission_not_granted",
        r"requested permissions to use .* but you haven't granted",
    ),
    (
        "permission_approval_required",
        r"requires approval|following parts? requires? approval",
    ),
    ("permission_unverifiable_cmd", r"can't be checked before it runs"),
    (
        "permission_dir_denied",
        r"directory that is denied by your permission|is outside the allowed|outside of the allowed",
    ),
    ("hook_blocked", r"hook error|blocking because|hook .*blocked"),
    ("session_ended_mid_call", r"Tool call interrupted: the session ended"),
    ("interrupted", r"^\[Request interrupted|interrupted by user"),
    ("read_before_write", r"File has not been read yet"),
    ("file_changed_since_read", r"File has been modified since read"),
    ("file_too_large", r"exceeds maximum allowed tokens"),
    ("edit_no_match", r"String to replace not found|Found \d+ matches of the string"),
    ("file_not_found", r"^File does not exist"),
    ("harness_blocked", r"^<tool_use_error>Blocked:"),
    ("unknown_skill", r"^<tool_use_error>Unknown skill"),
    ("edit_noop", r"^<tool_use_error>No changes to make"),
    ("tool_input_invalid", r"InputValidationError|tool_use_error"),
]
BASH_RULES = [
    ("sandbox_unshare", r"unshare: write failed|Operation not permitted"),
    ("missing_path", r"No such file or directory|cannot access|cannot open"),
    ("not_git_repo", r"not a git repository"),
    ("command_not_found", r"command not found"),
    ("python_traceback", r"Traceback \(most recent call last\)"),
    ("os_permission_denied", r"Permission denied"),
    (
        "ssh_failure",
        r"Host key verification failed|Could not read from remote|Connection refused|ssh:",
    ),
    (
        "git_conflict_or_dirty",
        r"unstaged changes|CONFLICT|would be overwritten|not possible to fast-forward|rejected",
    ),
    ("lint_or_format", r"would be reformatted|ruff|shellcheck|lint"),
    ("test_failure", r"FAILED|AssertionError|failed, \d+ passed|\d+ failed"),
    ("gh_api_error", r"HTTP \d{3}|GraphQL|gh: "),
    ("timeout", r"timed out|Timeout"),
    ("no_output_exit1", r"\AExit code 1\s*\Z"),
]


def classify_error(text: str, tool: str, ts: str | None) -> tuple[str, int | None]:
    """(category, exit code) of a failed tool call."""
    for cat, pat in ERROR_RULES:
        if re.search(pat, text, re.IGNORECASE | re.MULTILINE):
            return cat, None
    m = re.match(r"Exit code (\d+)", text)
    if m or tool == "Bash":
        code = int(m.group(1)) if m else None
        if code is not None and 130 <= code < 160:  # 128 + a signal; 129 is git usage
            return "exit:signal", code
        when = parse_ts(ts)
        if HAS_MOVED and when and when >= LAYOUT_MOVE and OLD_LAYOUT_RE.search(text):
            return "exit:stale_layout_path", code
        for cat, pat in BASH_RULES:
            if re.search(pat, text, re.MULTILINE):
                return f"exit:{cat}", code
        return "exit:other", code
    return "other", None


CORRECTION_RE = re.compile(
    r"^\s*(no\b|non\b|nope|stop\b|wait\b|don'?t\b|do not\b|never\b|wrong|that'?s (not|wrong)|"
    r"why (did|do) you|i (said|told you|asked)|actually\b|again\b|instead\b|"
    r"pas (ça|comme)|arrête|attention|ne (fais|touche)|pourquoi)",
    re.IGNORECASE,
)
COMMAND_RE = re.compile(r"<command-name>/?([^<]+)</command-name>")
EDIT_VIA_BASH = [
    (
        "python_heredoc",
        re.compile(r"python3? -( |$|\n| <<)[\s\S]*(write_text|\.write\()"),
    ),
    ("sed_in_place", re.compile(r"\bsed\s+(-[a-zA-Z]*i|--in-place)")),
    ("redirect_heredoc", re.compile(r"\b(cat|tee)\b[^|\n]*(>|tee\s+\S)[^|\n]*<<")),
]


def edit_via_bash(cmd: str) -> str | None:
    """How a Bash call writes a file the Edit/Write tools (and their hooks) never see."""
    return next((name for name, rx in EDIT_VIA_BASH if rx.search(cmd)), None)


# --- per-session state -------------------------------------------------------


@dataclass
class Call:
    ts: str | None
    tool: str
    key: str
    line: int
    sig: str | None = None


def parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts)
    except ValueError:
        return None


def ms_between(a: str | None, b: str | None) -> int | None:
    ta, tb = parse_ts(a), parse_ts(b)
    return int((tb - ta).total_seconds() * 1000) if ta and tb else None


def repo_key(cwd: str | None) -> str | None:
    """Where a session ran: `<Host>/<owner>/<repo>` for a clone by role (any host under
    ~/src, as logbook's home_key) or beside the code (HOSTS only), `scratch/<topic>`,
    else home's first folder (coarser than home_key: retro groups by place), `~`,
    `/tmp`; None elsewhere."""
    if not cwd:
        return None
    p = Path(cwd)
    if p.is_relative_to("/tmp"):
        return "/tmp"
    for root in CLONE_ROOTS:
        try:
            rel = p.relative_to(root)
        except ValueError:
            continue
        parts = rel.parts
        if not parts:
            continue
        if parts[0] == "scratch" and len(parts) > 1:
            return f"scratch/{parts[1]}"
        if parts[0] in HOSTS or root != CLONE_ROOTS[-1]:
            return "/".join(parts[:3])
        return parts[0]
    return "~" if str(p) == HOME else None


def test_reason(cwd: str | None) -> str | None:
    """Why a session is a test, from where it started: ~/tmp/ or /tmp/ (tools such as
    the eval builder start sessions there); before that rule, a tmp/ folder of a
    scratch topic or repository (legacy)."""
    c = cwd or ""
    if c == f"{HOME}/tmp" or c.startswith(f"{HOME}/tmp/"):
        return "cwd-under-~/tmp"
    if Path(c).is_relative_to("/tmp"):
        return "cwd-under-/tmp"
    if re.search(r"/tmp(/|$)", c.replace(HOME, "")):
        return "legacy-tmp-subfolder"
    return None


def suspect_reason(derived: list[dict], human_prompts: int) -> str | None:
    """A session started by another one with <= 2 prompts: maybe a test, never excluded."""
    if any(d.get("via") == "subprocess" for d in derived) and human_prompts <= 2:
        return "spawned-subprocess-probe"
    return None


def tool_key(name: str, inp: dict) -> tuple[str, str | None]:
    """(retry key, command signature) for one tool call."""
    if name == "Bash":
        sig = " | ".join(command_sigs(str(inp.get("command", ""))))
        return f"Bash:{sig}", sig
    if name in {"Edit", "Write", "Read", "NotebookEdit"}:
        return f"{name}:{inp.get('file_path', '')}", None
    if name == "Skill":
        return f"Skill:{inp.get('skill')}", None
    if name == "Agent":
        return f"Agent:{inp.get('subagent_type', 'general')}", None
    return name, None


def result_text(content) -> str:
    """The text of a tool result, given as a string or a list of blocks."""
    if isinstance(content, str):
        return content
    return " ".join(x.get("text", "") for x in content or [] if isinstance(x, dict))


def sender_of(r: dict) -> dict | None:
    """Who sent a prompt (its origin) when the record is one: a user record not from
    a `claude -p` run, or one queued while Claude worked; None for any other."""
    if r.get("type") == "attachment":
        r = r.get("attachment") or {}
        if r.get("type") != "queued_command":
            return None
    elif r.get("type") != "user" or r.get("promptSource") == "sdk":
        return None
    return r.get("origin") or {}


def is_typed_prompt(r: dict) -> bool:
    """A prompt the user typed (ARCHITECTURE.md, Typed prompts): a user record, or one
    queued while Claude worked, from a human; not a `claude -p` run's."""
    return (sender_of(r) or {}).get("kind") == "human"


def text_blocks(content) -> str:
    """A prompt's text: the string, or its text blocks (an image beside them)."""
    if isinstance(content, str):
        return content
    return "\n".join(
        x.get("text", "")
        for x in content or []
        if isinstance(x, dict) and x.get("type") == "text"
    )


def interrupt_category(text: str) -> str | None:
    """`tool_use` or `turn` for the harness's interrupt marker, else None."""
    if not text.startswith("[Request interrupted"):
        return None
    return "tool_use" if "tool use" in text else "turn"


def read_lines(path: Path) -> Iterator[str]:
    """A transcript's lines, one at a time: some are tens of megabytes."""
    with path.open(errors="replace") as transcript:
        yield from transcript


def extract_file(
    path: Path, agent: str, since: datetime, until: datetime
) -> tuple[dict, list[dict]] | None:
    """(session fields, the period's records) of one transcript; None if outside it."""
    recs: list[dict] = []
    pending: dict[str, Call] = {}
    recent_errors: dict[str, int] = {}  # retry key -> call index of its last error
    call_index = 0
    last_activity: str | None = None  # ts of last assistant message / turn end
    last_interrupt: str | None = None
    last_assistant_text = ""
    turn_open = False
    timestamps: list[str] = []
    derived: list[dict] = []
    m: dict = {"cwd": None, "human_prompts": 0, "title": None}
    n = 0
    last_turn_line = 0  # the last typed prompt or turn end
    # Answers calling nothing end a turn too, but Claude Code writes a message's blocks
    # on several lines: a text line ends the turn only if no line of its message calls.
    text_lines: list[tuple[int, str]] = []  # (line, message id) holding text, no call
    calling_messages: set[str] = set()
    seen_uuids: set[str] = set()

    def emit(kind: str, ts: str | None, line: int, **kw):
        recs.append(
            {
                "kind": kind,
                "ts": ts,
                "line": line,
                **{k: v for k, v in kw.items() if v is not None},
            }
        )

    def emit_peer(sender: dict, ts: str | None, line: int) -> None:
        """Another session's message (ARCHITECTURE.md, Typed prompts: relayed): its
        sender's name and the time, never the body. A subagent's hand-back, a bare
        agent id, is not another session."""
        scheme, is_address, _ = str(sender.get("from") or "").partition(":")
        if is_address:
            emit(
                "peer",
                ts,
                line,
                category=scheme,
                target=redact(str(sender.get("name") or "?"), 60),
            )

    for n, raw in enumerate(read_lines(path), 1):
        try:
            r = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(r, dict):
            continue
        uid = r.get("uuid")
        if uid:  # resumed transcripts repeat earlier lines
            if uid in seen_uuids:
                continue
            seen_uuids.add(uid)
        ts = r.get("timestamp")
        if ts:
            timestamps.append(ts)
        typ, sub = r.get("type"), r.get("subtype")
        m["cwd"] = m["cwd"] or r.get("cwd")

        if typ == "derived-from":
            s = r.get("sessions")
            s = json.loads(s) if isinstance(s, str) else s or []
            for d in s:
                if d not in derived:
                    derived.append(d)
        elif typ == "ai-title":
            m["title"] = (
                redact(str(r.get("aiTitle") or r.get("title") or ""), 60) or None
            )
        elif typ == "system":
            if sub == "turn_duration":
                last_activity, turn_open = ts, False
                last_turn_line = n
            elif sub == "api_error":
                emit("api_error", ts, n, category=f"retry{r.get('retryAttempt')}")
            elif sub == "model_refusal_fallback":
                emit("refusal_fallback", ts, n, category=r.get("apiRefusalCategory"))
            elif sub == "compact_boundary":
                cm = r.get("compactMetadata")
                cm = json.loads(cm) if isinstance(cm, str) else cm or {}
                emit("compaction", ts, n, category=cm.get("trigger"))
            elif sub == "local_command":
                for c in COMMAND_RE.findall(str(r.get("content", ""))):
                    emit("command", ts, n, skill=c.strip())
            elif sub == "informational" and r.get("level") == "warning":
                emit("warning", ts, n, category=r.get("tag") or "informational")
        elif typ == "attachment":
            a = r.get("attachment") or {}
            if a.get("type") == "hook_blocking_error":
                err = a.get("blockingError")
                err = (
                    err.get("blockingError", "")
                    if isinstance(err, dict)
                    else str(err or "")
                )
                fpath = re.search(r"in (\S+?):", err)
                ext = Path(fpath.group(1)).suffix if fpath else None
                kind = "lint" if "Lint problems" in err else "other"
                codes = sorted(
                    set(re.findall(r"\b(?:SC\d{4}|[A-Z]{1,5}\d{3,4})\b", err))
                )
                emit(
                    "hook_block",
                    ts,
                    n,
                    tool=a.get("hookName"),
                    category=kind,
                    target=ext,
                    sig=",".join(codes) or None,
                )
            elif agent == "main" and is_typed_prompt(r):
                m["human_prompts"] += 1
                emit("prompt", ts, n)
            elif (sender := sender_of(r)) and sender.get("kind") == "peer":
                emit_peer(sender, ts, n)  # sent while Claude worked
        elif typ == "assistant":
            msg = r.get("message") or {}
            turn_open = True
            for part in msg.get("content") or []:
                if part.get("type") == "text":
                    last_assistant_text = part.get("text", "")
                if part.get("type") != "tool_use":
                    continue
                name, inp = part.get("name", "?"), part.get("input") or {}
                key, sig = tool_key(name, inp)
                call_index += 1
                pending[part.get("id")] = Call(ts, name, key, n, sig)
                if key in recent_errors and call_index - recent_errors[key] <= 4:
                    emit("retry", ts, n, tool=name, sig=sig)
                emit(
                    "call",
                    ts,
                    n,
                    tool=name,
                    sig=sig,
                    category=edit_via_bash(str(inp.get("command", "")))
                    if name == "Bash"
                    else None,
                    skill=inp.get("skill") if name == "Skill" else None,
                    target=inp.get("subagent_type") if name == "Agent" else None,
                )
            content = msg.get("content") or []
            types = {part.get("type") for part in content if isinstance(part, dict)}
            message_id = str(msg.get("id") or f"line {n}")
            if "tool_use" in types:
                calling_messages.add(message_id)
            elif "text" in types:
                text_lines.append((n, message_id))
            last_activity = ts or last_activity
        elif typ == "user":
            msg = r.get("message") or {}
            content = msg.get("content")
            sender = r.get("origin") or {}
            origin = sender.get("kind")
            if origin == "peer":
                emit_peer(sender, ts, n)
                continue
            # A subagent's prompts come from its parent, not from the user.
            if agent == "main" and is_typed_prompt(r):
                text = text_blocks(content)
                m["human_prompts"] += 1
                last_turn_line = n
                emit("prompt", ts, n)
                gap = (
                    ms_between(last_activity, ts)
                    if last_activity and not turn_open
                    else None
                )
                if gap is not None and gap > 0:
                    asked = last_assistant_text.rstrip().endswith("?")
                    emit(
                        "wait",
                        ts,
                        n,
                        category="after_question" if asked else "idle_turn_end",
                        value=gap,
                    )
                for c in COMMAND_RE.findall(text):
                    emit("command", ts, n, skill=c.strip())
                body = re.sub(r"<[^>]+>[\s\S]*?</[^>]+>", "", text).strip()
                cue = CORRECTION_RE.match(body)
                if cue and "<command-name>" not in text:
                    emit("correction_cue", ts, n, category=cue.group(1).lower().strip())
                elif (
                    last_interrupt and (ms_between(last_interrupt, ts) or 1e9) < 300_000
                ):
                    emit("correction_cue", ts, n, category="prompt_after_interrupt")
                last_interrupt = None
                turn_open = True
                continue
            if isinstance(content, str):
                if cat := interrupt_category(content):
                    emit("interrupt", ts, n, category=cat)
                    last_interrupt = ts
                elif agent == "main" and origin is None and not r.get("isMeta"):
                    # A built-in command (/clear): no prompt, still a command.
                    for c in COMMAND_RE.findall(content):
                        emit("command", ts, n, skill=c.strip())
                continue
            for part in content or []:
                if part.get("type") == "text" and (
                    cat := interrupt_category(str(part.get("text", "")))
                ):
                    emit("interrupt", ts, n, category=cat)
                    last_interrupt = ts
                if part.get("type") != "tool_result":
                    continue
                call = pending.pop(part.get("tool_use_id"), None)
                tool = call.tool if call else "?"
                if call and tool == "AskUserQuestion":
                    emit(
                        "wait",
                        ts,
                        n,
                        category="ask_user_question",
                        value=ms_between(call.ts, ts),
                    )
                text = result_text(part.get("content"))
                if part.get("is_error"):
                    cat, code = classify_error(text, tool, ts)
                    kind = (
                        "permission" if cat.startswith("permission_") else "tool_error"
                    )
                    if cat == "interrupted":
                        kind = "interrupt"
                    if "the user said" in text.lower():
                        cat += "+feedback"
                    emit(
                        kind,
                        ts,
                        n,
                        tool=tool,
                        sig=call.sig if call else None,
                        category=cat,
                        exit_code=code,
                        fp=fingerprint(text),
                    )
                    if call:
                        recent_errors[call.key] = call_index
                elif call and tool in {"Edit", "Write", "Read"}:
                    lat = ms_between(call.ts, ts)
                    if (
                        lat and lat > 15000
                    ):  # a file tool that took >15 s most likely waited on a prompt
                        emit("slow_file_tool", ts, n, tool=tool, value=lat)

    # Ended on a pending call: one made after the last typed prompt, turn end or answer
    # calling nothing (a call left unanswered, then the turn's end, is no crash; later
    # notifications, other calls' results or a prompt queued meanwhile hide none).
    answers = [line for line, message in text_lines if message not in calling_messages]
    last_turn_line = max([last_turn_line, *answers])
    ends_pending = any(call.line > last_turn_line for call in pending.values())
    for call in pending.values():
        emit("unanswered_call", call.ts, call.line, tool=call.tool, sig=call.sig)

    ts_in = [t for t in (parse_ts(x) for x in timestamps) if t]
    if not any(since <= t < until for t in ts_in):  # idle in the period: not one of it
        return None
    m["start"] = min(ts_in).isoformat()
    m["derived_from"] = sorted({str(d["id"]) for d in derived if d.get("id")})
    m["repo"] = repo_key(m["cwd"])
    m["test"] = test_reason(m["cwd"])
    m["test_suspect"] = suspect_reason(derived, m["human_prompts"])
    m["cwd"] = (m["cwd"] or "").replace(HOME, "~")
    is_live = datetime.now(UTC).timestamp() - path.stat().st_mtime < 900  # 15 min
    if agent == "main" and not is_live and ends_pending:
        end = max(ts_in).isoformat()
        emit("possible_crash", end, n, category="ended_with_pending_call")
    # The period's events only; the session fields above cover the whole session.
    return m, [r for r in recs if (t := parse_ts(r["ts"])) and since <= t < until]


def iter_files(root: Path, with_subagents: bool) -> Iterator[tuple[Path, str, str]]:
    """(transcript, agent, session id) of every main and, if asked, subagent file;
    a subagent's session is its parent's."""
    for proj in sorted(p for p in root.iterdir() if p.is_dir()):
        for f in sorted(proj.glob("*.jsonl")):
            yield f, "main", f.stem
        if with_subagents:
            for f in sorted(proj.glob("*/subagents/*.jsonl")):
                yield f, "sub", f.parent.parent.name


def parse_period(a: argparse.Namespace) -> tuple[datetime, datetime]:
    """[since, until) in UTC from --week or --since/--until (both days included)."""
    if a.week:
        m = re.fullmatch(r"(\d{4})-W(\d{2})", a.week)
        if not m:
            sys.exit(f"--week {a.week!r}: expected YYYY-Www")
        first = date.fromisocalendar(int(m[1]), int(m[2]), 1)
        last = first + timedelta(days=6)
    elif a.since and a.until:
        first, last = date.fromisoformat(a.since), date.fromisoformat(a.until)
    else:
        sys.exit("give --week, or --since and --until")
    since = datetime(first.year, first.month, first.day, tzinfo=UTC)
    until = datetime(last.year, last.month, last.day, tzinfo=UTC) + timedelta(days=1)
    return since, until


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--week", help="ISO week, YYYY-Www")
    ap.add_argument("--since", help="YYYY-MM-DD, inclusive")
    ap.add_argument("--until", help="YYYY-MM-DD, inclusive")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--root", type=Path, default=TRANSCRIPTS)
    ap.add_argument(
        "--exclude-session",
        action="append",
        default=[],
        help="session id to skip (e.g. the retro's own)",
    )
    ap.add_argument("--subagents", action="store_true", help="include subagents")
    a = ap.parse_args()
    since, until = parse_period(a)
    a.out.mkdir(parents=True, exist_ok=True)
    n_sess = n_rec = 0
    main_sessions: set[str] = set()  # read before their subagents (iter_files)
    with (
        (a.out / "sessions.jsonl").open("w") as fs,
        (a.out / "records.jsonl").open("w") as fr,
    ):
        for f, agent, session in iter_files(a.root, a.subagents):
            if session in a.exclude_session:
                continue
            if agent == "sub" and session not in main_sessions:
                continue  # its main session wrote nothing in the period: no session
            if f.stat().st_mtime < since.timestamp():  # append-only: nothing new
                continue
            extracted = extract_file(f, agent, since, until)
            if extracted is None:
                continue
            meta, records = extracted
            if agent == "main":
                main_sessions.add(session)
            base = {
                "session": session,
                "agent": agent,
                "file": str(f.relative_to(a.root)),
            }
            fs.write(json.dumps({**base, **meta}) + "\n")
            n_sess += 1
            keys = {"repo": meta["repo"], "test": meta["test"]}
            for r in records:
                fr.write(json.dumps({**base, **keys, **r}) + "\n")
            n_rec += len(records)
    print(f"{n_sess} transcripts, {n_rec} records -> {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
