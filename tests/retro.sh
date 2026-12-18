#!/usr/bin/env bash
# Checks retro's extract.py on fixture transcripts in a temporary $HOME, then runs
# summarize.py on its output (polars through the caller's uv and its cache).
# Usage: tests/retro.sh     Prints each check; exit 1 on a failure.
set -euo pipefail

REPO_DIR=$(dirname "$(dirname "$(readlink -f "$0")")")
readonly SCRIPTS="$REPO_DIR/plugins/logbook/skills/retro/scripts"

readonly REAL_HOME=$HOME  # uv and its cache, for summarize.py
# Not under /tmp: retro takes sessions there for tests.
[[ $REPO_DIR != /tmp/* ]] || { echo "tests/retro.sh: run it from a clone outside /tmp" >&2; exit 1; }
mkdir -p "$REPO_DIR/tmp"
HOME=$(mktemp -d "$REPO_DIR/tmp/retro-test.XXXXXX")
export HOME
trap 'rm -rf -- "$HOME"' EXIT

projects=$HOME/.claude/projects
main_dir=$projects/-src-GitHub-owner-repo
mkdir -p "$main_dir/session-a/subagents" "$projects/-tmp-probe"

# Session a: a prompt before the week, then the week's events. Commands and message
# bodies carry markers that must never reach the output.
cat >"$main_dir/session-a.jsonl" <<JSONL
{"type":"user","uuid":"a1","timestamp":"2026-12-01T09:00:00Z","cwd":"$HOME/src/GitHub/owner/repo","origin":{"kind":"human"},"message":{"content":"a prompt before the week"}}
{"type":"user","uuid":"a2","timestamp":"2026-12-10T10:00:00Z","origin":{"kind":"human"},"message":{"content":"a prompt in the week"}}
{"type":"assistant","uuid":"a3","timestamp":"2026-12-10T10:00:05Z","message":{"content":[{"type":"tool_use","id":"t1","name":"Bash","input":{"command":"pkill -f COMMANDMARKER"}}]}}
{"type":"user","uuid":"a4","timestamp":"2026-12-10T10:00:06Z","message":{"content":[{"type":"tool_result","tool_use_id":"t1","is_error":true,"content":"Exit code 144"}]}}
{"type":"assistant","uuid":"a5","timestamp":"2026-12-10T10:01:00Z","message":{"content":[{"type":"tool_use","id":"t2","name":"Bash","input":{"command":"git diff --bogus"}}]}}
{"type":"user","uuid":"a6","timestamp":"2026-12-10T10:01:01Z","message":{"content":[{"type":"tool_result","tool_use_id":"t2","is_error":true,"content":"Exit code 129\nusage: git diff"}]}}
{"type":"assistant","uuid":"a7","timestamp":"2026-12-10T10:02:00Z","message":{"content":[{"type":"tool_use","id":"t3","name":"Bash","input":{"command":"ls ~/GitHub/owner"}}]}}
{"type":"user","uuid":"a8","timestamp":"2026-12-10T10:02:01Z","message":{"content":[{"type":"tool_result","tool_use_id":"t3","is_error":true,"content":"Exit code 2\nls: cannot access '~/GitHub/owner': No such file or directory"}]}}
{"type":"assistant","uuid":"a9","timestamp":"2026-12-12T10:00:00Z","message":{"content":[{"type":"tool_use","id":"t4","name":"Bash","input":{"command":"ls ~/GitHub/owner"}}]}}
{"type":"user","uuid":"a10","timestamp":"2026-12-12T10:00:01Z","message":{"content":[{"type":"tool_result","tool_use_id":"t4","is_error":true,"content":"Exit code 2\nls: cannot access '~/GitHub/owner': No such file or directory"}]}}
{"type":"user","uuid":"a11","timestamp":"2026-12-12T11:00:00Z","isMeta":true,"origin":{"kind":"peer","from":"uds:/run/peer.sock","name":"Local sender","body":"BODYMARKER"},"message":{"content":"BODYMARKER"}}
{"type":"user","uuid":"a12","timestamp":"2026-12-12T11:01:00Z","isMeta":true,"origin":{"kind":"peer","from":"bridge:session_x","name":"Remote sender","body":"BODYMARKER"},"message":{"content":"BODYMARKER"}}
{"type":"user","uuid":"a13","timestamp":"2026-12-12T11:02:00Z","isMeta":true,"origin":{"kind":"peer","from":"a6f7","senderTaskId":"a6f7","body":"BODYMARKER"},"message":{"content":"BODYMARKER"}}
{"type":"attachment","uuid":"a14","timestamp":"2026-12-12T11:03:00Z","attachment":{"type":"queued_command","prompt":"BODYMARKER","origin":{"kind":"peer","from":"uds:/run/peer2.sock","name":"Queued sender","body":"BODYMARKER"}}}
{"type":"assistant","uuid":"a15","timestamp":"2026-12-12T12:00:00Z","message":{"content":[{"type":"tool_use","id":"t5","name":"Bash","input":{"command":"grep x <<< word\ngit push"}}]}}
{"type":"user","uuid":"a16","timestamp":"2026-12-12T12:00:01Z","message":{"content":[{"type":"tool_result","tool_use_id":"t5","is_error":true,"content":"<tool_use_error>Blocked: sleep 60 followed by gh</tool_use_error>"}]}}
{"type":"user","uuid":"a14","timestamp":"2026-12-14T09:00:00Z","origin":{"kind":"human"},"message":{"content":"a prompt after the week"}}
JSONL

cat >"$main_dir/session-a/subagents/agent-1.jsonl" <<'JSONL'
{"type":"user","uuid":"s0","isSidechain":true,"timestamp":"2026-12-10T10:04:00Z","message":{"content":"Do not edit files: the parent's task"}}
{"type":"assistant","uuid":"s1","timestamp":"2026-12-10T10:05:00Z","message":{"content":[{"type":"tool_use","id":"s2","name":"Bash","input":{"command":"cat missing"}}]}}
{"type":"user","uuid":"s3","timestamp":"2026-12-10T10:05:01Z","message":{"content":[{"type":"tool_result","tool_use_id":"s2","is_error":true,"content":"Exit code 1\ncat: missing: No such file or directory"}]}}
JSONL

# Session b: events in the week, but last modified before it: never opened.
cat >"$main_dir/session-b.jsonl" <<'JSONL'
{"type":"user","uuid":"b1","timestamp":"2026-12-10T10:00:00Z","origin":{"kind":"human"},"message":{"content":"never read"}}
JSONL
touch -d 2026-12-01T00:00:00Z "$main_dir/session-b.jsonl"

# Session c: started under /tmp, a test session.
cat >"$projects/-tmp-probe/session-c.jsonl" <<'JSONL'
{"type":"user","uuid":"c1","timestamp":"2026-12-10T10:00:00Z","cwd":"/tmp/probe","origin":{"kind":"human"},"message":{"content":"a test prompt"}}
JSONL

# Session d: a call left unanswered mid-week, then a clean end: no crash.
cat >"$main_dir/session-d.jsonl" <<'JSONL'
{"type":"user","uuid":"d1","timestamp":"2026-12-10T09:00:00Z","origin":{"kind":"human"},"message":{"content":"start"}}
{"type":"assistant","uuid":"d2","timestamp":"2026-12-10T09:00:05Z","message":{"content":[{"type":"tool_use","id":"d3","name":"Bash","input":{"command":"sleep 1"}}]}}
{"type":"user","uuid":"d4","timestamp":"2026-12-10T09:05:00Z","origin":{"kind":"human"},"message":{"content":"carry on"}}
{"type":"assistant","uuid":"d5","timestamp":"2026-12-10T09:05:05Z","message":{"content":[{"type":"text","text":"done"}]}}
JSONL
touch -d 2026-12-10T10:00:00Z "$main_dir/session-d.jsonl"

# Session f: ends with a call unanswered, after another call's result and a notification:
# a possible crash.
cat >"$main_dir/session-f.jsonl" <<'JSONL'
{"type":"user","uuid":"f1","timestamp":"2026-12-11T09:00:00Z","origin":{"kind":"human"},"message":{"content":"start"}}
{"type":"assistant","uuid":"f2","timestamp":"2026-12-11T09:00:05Z","message":{"content":[{"type":"tool_use","id":"f3","name":"Bash","input":{"command":"sleep 1"}}]}}
{"type":"assistant","uuid":"f4","timestamp":"2026-12-11T09:00:06Z","message":{"content":[{"type":"tool_use","id":"f5","name":"Read","input":{"file_path":"x"}}]}}
{"type":"user","uuid":"f6","timestamp":"2026-12-11T09:00:07Z","message":{"content":[{"type":"tool_result","tool_use_id":"f5","content":"x"}]}}
{"type":"user","uuid":"f7","timestamp":"2026-12-11T09:00:08Z","isMeta":true,"origin":{"kind":"task-notification"},"message":{"content":"a notification"}}
JSONL
touch -d 2026-12-11T10:00:00Z "$main_dir/session-f.jsonl"

# Session g: a call unanswered, then an answer calling nothing (no turn_duration): no crash.
cat >"$main_dir/session-g.jsonl" <<'JSONL'
{"type":"user","uuid":"g1","timestamp":"2026-12-11T11:00:00Z","origin":{"kind":"human"},"message":{"content":"start"}}
{"type":"assistant","uuid":"g2","timestamp":"2026-12-11T11:00:05Z","message":{"content":[{"type":"tool_use","id":"g3","name":"Bash","input":{"command":"sleep 1"}}]}}
{"type":"assistant","uuid":"g4","timestamp":"2026-12-11T11:00:09Z","message":{"content":[{"type":"text","text":"done"}]}}
JSONL
touch -d 2026-12-11T12:00:00Z "$main_dir/session-g.jsonl"

# Session h: a call unanswered, then a turn end: no crash.
cat >"$main_dir/session-h.jsonl" <<'JSONL'
{"type":"user","uuid":"h1","timestamp":"2026-12-11T13:00:00Z","origin":{"kind":"human"},"message":{"content":"start"}}
{"type":"assistant","uuid":"h2","timestamp":"2026-12-11T13:00:05Z","message":{"content":[{"type":"tool_use","id":"h3","name":"Bash","input":{"command":"sleep 1"}}]}}
{"type":"system","subtype":"turn_duration","uuid":"h4","timestamp":"2026-12-11T13:00:09Z"}
JSONL
touch -d 2026-12-11T14:00:00Z "$main_dir/session-h.jsonl"

# Session i: a call pending, a prompt queued meanwhile, then the end: a possible crash.
cat >"$main_dir/session-i.jsonl" <<'JSONL'
{"type":"user","uuid":"i1","timestamp":"2026-12-11T15:00:00Z","origin":{"kind":"human"},"message":{"content":"start"}}
{"type":"assistant","uuid":"i2","timestamp":"2026-12-11T15:00:05Z","message":{"content":[{"type":"tool_use","id":"i3","name":"Bash","input":{"command":"sleep 1"}}]}}
{"type":"attachment","uuid":"i4","timestamp":"2026-12-11T15:00:07Z","attachment":{"type":"queued_command","prompt":"also this","origin":{"kind":"human"}}}
JSONL
touch -d 2026-12-11T16:00:00Z "$main_dir/session-i.jsonl"

# Session j: the typed-prompt fixture (one for the log, debrief and retro tests):
# typed prompts, with an image or queued, and relayed ones (local, remote, queued);
# a built-in command, a `claude -p` prompt, a subagent's hand-back: neither.
cp "$REPO_DIR/tests/prompts.jsonl" "$main_dir/session-j.jsonl"
touch -d 2026-12-11T18:00:00Z "$main_dir/session-j.jsonl"

# Session k: one message over two lines, its call then its text, the call unanswered:
# a possible crash (the text is no answer calling nothing).
cat >"$main_dir/session-k.jsonl" <<'JSONL'
{"type":"user","uuid":"k1","timestamp":"2026-12-11T19:00:00Z","origin":{"kind":"human"},"message":{"content":"start"}}
{"type":"assistant","uuid":"k2","timestamp":"2026-12-11T19:00:05Z","message":{"id":"msg_k","content":[{"type":"tool_use","id":"k3","name":"Bash","input":{"command":"sleep 1"}}]}}
{"type":"assistant","uuid":"k4","timestamp":"2026-12-11T19:00:06Z","message":{"id":"msg_k","content":[{"type":"text","text":"running it"}]}}
JSONL
touch -d 2026-12-11T20:00:00Z "$main_dir/session-k.jsonl"

# Session e: before the week and after it, nothing in it: not one of its sessions.
cat >"$main_dir/session-e.jsonl" <<'JSONL'
{"type":"user","uuid":"e1","timestamp":"2026-12-01T09:00:00Z","origin":{"kind":"human"},"message":{"content":"before"}}
{"type":"user","uuid":"e2","timestamp":"2026-12-15T09:00:00Z","origin":{"kind":"human"},"message":{"content":"after"}}
JSONL
touch -d 2026-12-15T10:00:00Z "$main_dir/session-e.jsonl"
# Its subagent worked in the week: no session of the week either, with --subagents.
mkdir -p "$main_dir/session-e/subagents"
cat >"$main_dir/session-e/subagents/agent-2.jsonl" <<'JSONL'
{"type":"assistant","uuid":"e3","timestamp":"2026-12-10T10:05:00Z","message":{"content":[{"type":"tool_use","id":"e4","name":"Bash","input":{"command":"cat gone"}}]}}
{"type":"user","uuid":"e5","timestamp":"2026-12-10T10:05:01Z","message":{"content":[{"type":"tool_result","tool_use_id":"e4","is_error":true,"content":"Exit code 1"}]}}
JSONL

failures=0
check() {  # check <description> <expected> <actual>
  if [[ $2 == "$3" ]]; then
    echo "ok   $1"
  else
    echo "FAIL $1: expected '$2', got '$3'"
    failures=$((failures + 1))
  fi
}
count() {  # count <output dir> <jq filter>: matching records
  jq -c "select($2)" "$1/records.jsonl" | wc -l | tr -d ' '
}

out=$HOME/out
"$SCRIPTS/extract.py" --week 2026-W50 --out "$out" 2>/dev/null
check "week's prompts only" 1 "$(count "$out" '.kind == "prompt" and .session == "session-a"')"
check "killed by a signal" 1 "$(count "$out" '.category == "exit:signal" and .exit_code == 144')"
check "exit 129 is not a signal" 1 "$(count "$out" '.category == "exit:other" and .exit_code == 129')"
check "old layout before the move" 1 "$(count "$out" '.category == "exit:missing_path"')"
check "old layout after the move" 1 "$(count "$out" '.category == "exit:stale_layout_path"')"
check "peers: local, remote and queued while Claude worked" "bridge:Remote sender,uds:Local sender,uds:Queued sender" \
  "$(jq -r 'select(.kind == "peer" and .session == "session-a") | "\(.category):\(.target)"' "$out/records.jsonl" | sort | paste -sd,)"
check "peers of the typed-prompt fixture: not a subagent's hand-back" "bridge:Remote sender,uds:Local sender,uds:Queued sender" \
  "$(jq -r 'select(.kind == "peer" and .session == "session-j") | "\(.category):\(.target)"' "$out/records.jsonl" | sort | paste -sd,)"
check "no subagents by default" 0 "$(count "$out" '.agent == "sub"')"
check "unanswered mid-session, clean end: no crash" 0 "$(count "$out" '.kind == "possible_crash" and .session == "session-d"')"
check "ends on an unanswered call: a possible crash" 1 "$(count "$out" '.kind == "possible_crash" and .session == "session-f"')"
check "unanswered, then an answer calling nothing: no crash" 0 "$(count "$out" '.kind == "possible_crash" and .session == "session-g"')"
check "unanswered, then a turn end: no crash" 0 "$(count "$out" '.kind == "possible_crash" and .session == "session-h"')"
check "a message's text after its own unanswered call: a possible crash" 1 "$(count "$out" '.kind == "possible_crash" and .session == "session-k"')"
check "pending, a prompt queued meanwhile: a possible crash" 1 "$(count "$out" '.kind == "possible_crash" and .session == "session-i"')"
check "unanswered mid-session still recorded" 1 "$(count "$out" '.kind == "unanswered_call" and .session == "session-d"')"
check "typed prompts: with an image or queued; not a claude -p run's nor a command" 2 \
  "$(count "$out" '.kind == "prompt" and .session == "session-j"')"
check "a built-in command is no prompt, still a command" clear \
  "$(jq -r 'select(.kind == "command" and .session == "session-j") | .skill' "$out/records.jsonl")"
check "idle in the week: no session" 0 "$(jq -c 'select(.session == "session-e")' "$out/sessions.jsonl" | wc -l | tr -d ' ')"
check "a session in a clone is no test" null "$(jq -r 'select(.session == "session-a") | .test' "$out/sessions.jsonl")"
check "old file not opened" 0 "$(jq -c 'select(.session == "session-b")' "$out/sessions.jsonl" | wc -l | tr -d ' ')"
check "/tmp session is a test" cwd-under-/tmp \
  "$(jq -r 'select(.session == "session-c") | .test' "$out/sessions.jsonl")"
check "no command text or body" 0 "$(cat "$out"/*.jsonl | grep -c -e COMMANDMARKER -e BODYMARKER || true)"

"$SCRIPTS/extract.py" --since 2026-12-07 --until 2026-12-13 --subagents --out "$out" 2>/dev/null
check "--subagents adds them" 1 "$(count "$out" '.agent == "sub" and .category == "exit:missing_path"')"
check "a subagent whose session is not the period's: left out" 0 \
  "$(cat "$out"/*.jsonl | jq -c 'select(.session == "session-e")' | wc -l | tr -d ' ')"
check "a subagent's task is no prompt" 0 "$(count "$out" '.agent == "sub" and (.kind == "prompt" or .kind == "correction_cue")')"
check "harness block has its category" 1 "$(count "$out" '.category == "harness_blocked"')"
check "here-string keeps later commands" 1 "$(count "$out" '.kind == "call" and .sig == "grep | git push"')"

check "repo keys: any host by role, home's folders, scratch" ok "$(python3 -I -c '
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from extract import repo_key
home = Path.home()
assert repo_key(f"{home}/src/GitLab/owner/repo/deep") == "GitLab/owner/repo"
assert repo_key(f"{home}/GitHub/owner/repo") == "GitHub/owner/repo"
assert repo_key(f"{home}/scratch/topic/deep") == "scratch/topic"
assert repo_key(f"{home}/ops/deep") == "ops"
print("ok")
' "$SCRIPTS")"

summary=$(HOME=$REAL_HOME "$SCRIPTS/summarize.py" "$out")
check "summary counts the week's main sessions" 1 \
  "$(grep -c '^In the period: real main sessions: 8, .*human prompts: 11, tool calls: 13' <<<"$summary")"
check "summary has the counts table" 1 "$(grep -c '^### Counts by kind and signature' <<<"$summary")"
check "summary lists the flagged spots" 1 "$(grep -c '^### Flagged spots' <<<"$summary")"

# price.py: one response a model card, each counted once across files and lines.
priced=$HOME/priced/-src-GitHub-owner-repo
mkdir -p "$priced/session-p/subagents" "$priced/session-p/remote-control"
# Opus 5.5, its two content blocks on two lines: 1M each of input, output, cache read,
# 5-minute and 1-hour cache writes: 4 + 20 + 0.20 + 5 + 8 = 37.20.
opus='{"type":"assistant","requestId":"req_1","timestamp":"2026-12-10T10:00:00Z","message":{"id":"msg_1","model":"claude-opus-5-5","usage":{"input_tokens":1000000,"output_tokens":1000000,"cache_read_input_tokens":1000000,"cache_creation_input_tokens":2000000,"cache_creation":{"ephemeral_5m_input_tokens":1000000,"ephemeral_1h_input_tokens":1000000},"speed":"standard"}}}'
cat >"$priced/session-p.jsonl" <<JSONL
$opus
$opus
{"type":"assistant","requestId":"req_2","timestamp":"2026-12-10T10:01:00Z","message":{"id":"msg_2","model":"claude-haiku-5-5","usage":{"input_tokens":200000,"output_tokens":1000000}}}
{"type":"assistant","requestId":"req_3","timestamp":"2026-12-10T10:02:00Z","message":{"id":"msg_3","model":"claude-haiku-5-5","usage":{"input_tokens":100000,"output_tokens":1000000}}}
{"type":"assistant","timestamp":"2026-12-10T10:03:00Z","message":{"id":"msg_4","model":"<synthetic>","usage":{"input_tokens":1}}}
{"type":"assistant","requestId":"req_5","timestamp":"2026-12-06T23:59:00Z","message":{"id":"msg_5","model":"claude-opus-5-5","usage":{"output_tokens":1000000}}}
JSONL
# Remote control's copy of the session: no response twice.
printf '%s\n' "$opus" >"$priced/session-p/remote-control/session-p.jsonl"
# A subagent on Sonnet 5.5, an older usage with no TTL breakdown: 2 + 2.50 = 4.50.
cat >"$priced/session-p/subagents/agent-p.jsonl" <<'JSONL'
{"type":"assistant","requestId":"req_6","timestamp":"2026-12-13T23:59:00Z","message":{"id":"msg_6","model":"claude-sonnet-5-5","usage":{"input_tokens":1000000,"cache_creation_input_tokens":1000000}}}
JSONL
prices=$("$SCRIPTS/price.py" --week 2026-W50 --root "$HOME/priced")
check "price: each response once, at its rates" "| claude-opus-5-5 | 1 | 1.00M | 2.00M | 1.00M | 1.00M | 37.20 |" \
  "$(grep 'claude-opus' <<<"$prices")"
check "price: Haiku 5.5's long-prompt card past 100K tokens: 2.60 + 0.51" \
  "| claude-haiku-5-5 | 2 | 0.30M | 0.00M | 0.00M | 2.00M | 3.11 |" "$(grep 'claude-haiku' <<<"$prices")"
check "price: subagents counted, an untyped cache write as 5 minutes" \
  "| claude-sonnet-5-5 | 1 | 1.00M | 1.00M | 0.00M | 0.00M | 4.50 |" "$(grep 'claude-sonnet' <<<"$prices")"
check "price: the total, no synthetic message, none outside the week" \
  "| total | 4 | 2.30M | 3.00M | 1.00M | 3.00M | 44.81 |" "$(tail -1 <<<"$prices")"
printf '%s\n' '{"type":"assistant","requestId":"req_7","timestamp":"2026-12-10T10:00:00Z","message":{"id":"msg_7","model":"claude-new-9","usage":{"input_tokens":1}}}' \
  >"$priced/session-q.jsonl"
check "price: an unknown model stops it" $'price.py: no price for model \'claude-new-9\': add it to RATES_BY_MODEL\n1' \
  "$("$SCRIPTS/price.py" --week 2026-W50 --root "$HOME/priced" 2>&1 >/dev/null; echo "$?")"
printf '%s\n' '{"type":"assistant","requestId":"req_7","timestamp":"2026-12-10T10:00:00Z","message":{"id":"msg_7","model":"claude-opus-5-5","usage":{"input_tokens":1,"speed":"fast"}}}' \
  >"$priced/session-q.jsonl"
check "price: fast mode stops it" $'price.py: speed \'fast\' is not priced (fast mode): add its rates\n1' \
  "$("$SCRIPTS/price.py" --week 2026-W50 --root "$HOME/priced" 2>&1 >/dev/null; echo "$?")"

((failures == 0)) || { echo "$failures check(s) failed"; exit 1; }
