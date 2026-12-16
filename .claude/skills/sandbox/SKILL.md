---
name: sandbox
description: Start, rebuild or stop mneme's sandbox - a Claude session with Remote Control, in a detached tmux session, that loads this working tree's plugins (no reinstall) on fresh copies of the notebooks and memex, so /todo, /milestone, /debrief, /triage and memex can be tried on today's real data without touching it. Use when the user asks for the sandbox, a dev or test environment for mneme, or to try a plugin change before release.
argument-hint: start | stop | build
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/sandbox.sh *)
---

# mneme's sandbox

```
${CLAUDE_SKILL_DIR}/scripts/sandbox.sh start|stop|build
```

No argument: `start`.

- `start` rebuilds the sandbox and starts Claude in it: tmux session and Remote Control
  both named `mneme-sandbox`. Report the session URL from the pane and the attach
  command. It refuses while the sandbox runs, since a start replaces its data: offer
  to attach, or to `stop` then `start`, never decide it for the user.
- `stop` stops the tmux session; the data stays until the next start.
- `build` only rebuilds the data (for running a script by hand:
  `HOME=<printed path> <script>`); it refuses while the sandbox runs too.

What it isolates, to tell the user when it matters: `~/notes`, `~/memex` and
`~/.cache/memex` are copies whose git remotes refuse pushes; every other entry of the sandbox
HOME links to the real one (`~/src`, `~/.claude`, `~/.config`). Its sessions are
saved in the real `~/.claude`. A plugin change shows in a new sandbox session
(`stop`, `start`): plugins load when Claude starts.
