---
name: mneme-sandbox
description: Start, rebuild or stop mneme's sandbox - a Claude session with Remote Control, in a detached tmux session, that loads this working tree's plugins (no reinstall) on fresh copies of the notebooks and logbook's data, so /todo, /debrief, /triage and logbook can be tried on today's real data without touching it. Use when the user asks for the sandbox, a dev or test environment for mneme, or to try a plugin change before release.
argument-hint: start | stop | build
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/sandbox.sh *)
---

# mneme's sandbox

Named `mneme-sandbox`: Claude Code's built-in `/sandbox` (terminal only) would shadow
a skill named `sandbox`, and Remote Control could not run it.

```
${CLAUDE_SKILL_DIR}/scripts/sandbox.sh start|stop|build
```

No argument: `start`. What the sandbox copies, links and turns off: the script's header.

- `start` rebuilds the sandbox and starts Claude in it: tmux session and Remote Control
  both named `mneme-sandbox`. Report the session URL from the pane and the attach
  command. What a running sandbox sees of the working tree: its scripts at every
  call, half-finished edits included; skills' text, descriptions and hooks only from
  the next start. So finish a change, then restart; a restart also replaces what was
  written in the sandbox (goals set there included).
- `stop` stops the tmux session and waits for its processes (Claude, what its hooks
  detached) to exit; the data stays until the next start.
- `build` only rebuilds the data, for running a script by hand
  (`HOME=<printed path> <script>`).

`start` and `build` refuse while the sandbox runs (or a process of its plugins does:
Claude, its hooks, logbook's writer), since a rebuild replaces its data:
offer to attach, or to `stop` then `start`; never decide it for the user.
