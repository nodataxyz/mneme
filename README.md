# mneme

A Claude Code marketplace for an agent's information system: what happened (log),
what is authored (tasks, in goals when wanted, and notes), and one report over all of it (debrief).

Design: [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Plugins

| Plugin | Skills | Use |
|---|---|---|
| `logbook` | `log`, `retro` | The record that writes itself: a session log from transcripts, searched with `/log`, and an encrypted backup; `/retro`, a weekly report on what slowed sessions down and what the week cost at API prices |
| `memo` | `todo`, `note` | Each project's tasks in a managed `TODO.md` (`?` questions and `!` actions for the user, optional `due` dates; goals, a heading each, only when you want them: `/todo goals` proposes the grouping) and the machine's focus list (your order of projects, across owners, `~/.config/mneme/focus`), checked after every edit by a hook, which also rewrites a local calendar of the due dates (`~/.local/share/mneme/due.ics`, `todo.sh ics`); working notes, written on request or when a session decides or finds something that outlives its task, until turned into docs |
| | `debrief`, `triage` | `/debrief [machine\|<repository>] [period] [detail]`: one read-only report. On the machine, one screen: your milestones (a `milestone: YYYY-MM-DD` line in a reference note), the focus list's projects with a line per goal and one word for who holds its next step, and In all: what the agent can do alone, what waits on you, what is at risk. With `detail`, a period or a repository: Done, Running, Waiting on you (and every risk, on the machine). `/triage`: what waits on you, one project at a time, by goal, answers recorded with `/todo`. |

Each works alone; enable the ones you want.

## Install

```
claude plugin marketplace add nodataxyz/mneme
claude plugin install logbook@mneme   # the record: log, retro, backup
claude plugin install memo@mneme      # the work: tasks, notes, the report
```

Or in `~/.claude/settings.json`: the marketplace under `extraKnownMarketplaces`
(`{"source": {"source": "github", "repo": "nodataxyz/mneme"}}`) and the plugins
under `enabledPlugins` (`"memo@mneme": true`, …).

`logbook` writes its log to `~/logbook/log` and its state to `~/.cache/logbook/`. It expects
clones at `~/<Host>/<owner>/<repo>`, or `~/src/<Host>/<owner>/<repo>` (code and
notes apart); both layouts give the same scopes and log entries. `retro`
writes its reports to `~/logbook/retro` and needs `uv` (its summary runs polars
through `uv run --script`) and `gitleaks`.

Backup (optional, needs `age` and `zstd`): set `LOGBOOK_BACKUP_DIR` (a git clone to
push encrypted archives to) and `LOGBOOK_BACKUP_RECIPIENTS` (an age recipients file
holding public keys only) in the `env` of your Claude Code settings. Design and
restore: `ARCHITECTURE.md` › Backup.

`memo` needs [folio](https://github.com/dixie6502/folio) on `PATH`, and `note` needs GNU
`date` (a note's age) and `wkref` for its links. Every `TODO.md` and note lives in the current
folder's folio notebook, outside the clones: the owner's store
(`~/notes/<owner>/notebooks`, or `~/<Host>/<owner>/notebooks` beside the clones),
or a local `notes/` folder elsewhere. folio's `folio-sync` service syncs the
stores; `memo` never commits. Do not enable it next to another plugin that ships
a `todo` skill: both would manage open items.

At its start, `memo` tells a session its own project's notebook (the folder's, as
`folio --dir` finds it). Its name trigger (a hook on each of your messages) points Claude to the project
(notebook, clone) or the note a message names. Optional, in the `env` of your Claude Code settings:

- `MNEME_AGENT_OWNER`: the owner whose store holds the agent's own notes (this
  machine, its tools), matched in every session; other owners' only in their own
  clones and notebooks, all of them outside clones.

`debrief` reads GitHub through `gh` when it is logged in. Its Waiting on you
section needs, in the `env` of your Claude Code settings:

- `DEBRIEF_OWNERS`: the owners whose pull requests and notebook stores it reads,
  separated by spaces; unset, the section says so and reads nothing.
- `DEBRIEF_USER_LOGIN`: your GitHub login, for the reviews requested from you.
  Approved pull requests are listed unless they go into `staging`, where agents
  merge their own.
- `DEBRIEF_GO_REPOSITORIES` (optional): repositories whose every open pull
  request waits for your go.

Its Health section reads what is there (logbook's state, `folio`, systemd user
units) and says what is not set up.

Tests: `tests/home-layouts.sh`, `tests/debrief.sh`, `tests/screens.sh`, `tests/retro.sh`,
`tests/memo.sh` and `tests/sandbox.sh` (also run by `pre-commit`).

## Updating

```
claude plugin marketplace update mneme
claude plugin update memo@mneme   # and logbook@mneme
```

Running sessions keep the old copy until reloaded. With the separate `relay` plugin
([toolshed](https://github.com/nodataxyz/toolshed)'s):

- Sessions of the Claude app, under the Remote Control services: `/relay:restart`
  after the update. It lists the sessions it will end and asks first, then resumes them
  in tmux; those already in tmux are usually not touched.
- Sessions in tmux: `/relay:reload memo@mneme`, which updates the plugin and reloads them.

Without `relay`, type `/reload-plugins` in each session.

## Migrate

From `memo@toolshed` and `debrief@toolshed`: replace both with `memo@mneme` in one
settings change (never both copies at once), keeping the `DEBRIEF_*` variables. Older
names and layouts: `ARCHITECTURE.md` › Earlier layouts.

## Develop

Load a plugin from the clone for one session, without installing it:

```
claude --plugin-dir ./plugins/<plugin>
```

Check the manifests with `claude plugin validate .`.

To try a change on today's real data without touching it, run `/mneme-sandbox` from a
session in the clone. It starts Claude with this working tree's plugins on fresh copies
of the notebooks and logbook's data. What it copies, links and turns off is described in the
header of `.claude/skills/mneme-sandbox/scripts/sandbox.sh`.
