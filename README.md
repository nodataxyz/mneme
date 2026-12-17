# mneme

A Claude Code marketplace for an agent's information system: what happened (log),
what is authored (goals, tasks and notes), and one report over all of it (debrief).

Design: [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Plugins

| Plugin | Skills | Use |
|---|---|---|
| `logbook` | `log`, `retro` | The record that writes itself: a session log from transcripts, searched with `/log`, and an encrypted backup; `/retro`, a weekly report on what slowed sessions down and what the week cost at API prices |
| `memo` | `todo`, `note` | Each project's goals and their tasks in a managed `TODO.md` (a heading per goal, `?` questions and `!` actions for the user, optional `due` dates; `/todo goals` proposes the grouping) and the machine's focus list (your order of projects, across owners, `~/.config/mneme/focus`), checked after every edit by a hook; working notes, written only on request, until turned into docs |
| `debrief` | `debrief`, `triage` | `/debrief [machine\|now\|<repository>] [period] [detail]`: one read-only report. On the machine, the overview: Running, Waits on you (what blocks a goal), Changed since you last looked, and At risk when something is wrong; `/debrief now`: the focus list's projects with their goals, then the others active this week. With `detail`, a period or a repository: Done, Running, Waiting on you. `/triage`: what waits on you, one item at a time, answers recorded with `/todo`. |

Each works alone; enable the ones you want.

## Install

```
claude plugin marketplace add nodataxyz/mneme
claude plugin install logbook@mneme   # the record: log, retro, backup
claude plugin install memo@mneme      # open items and notes
claude plugin install debrief@mneme   # the report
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

`memo` needs [folio](https://github.com/dixie6502/folio) on `PATH` and GNU
`date` (due dates), and `note` needs `wkref` for its links. Every `TODO.md` and note lives in the current
folder's folio notebook, outside the clones: the owner's store
(`~/notes/<owner>/notebooks`, or `~/<Host>/<owner>/notebooks` beside the clones),
or a local `notes/` folder elsewhere. folio's `folio-sync` service syncs the
stores; `memo` never commits. Do not enable it next to another plugin that ships
a `todo` skill: both would manage open items.

`memo`'s name trigger (a hook on each of your messages) points Claude to the project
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

Tests: `tests/home-layouts.sh`, `tests/debrief.sh`, `tests/retro.sh`, `tests/memo.sh`
and `tests/sandbox.sh` (also run by `pre-commit`).

## Migrate

Once per host, from the clone (details: `ARCHITECTURE.md` › Migration):

- `memo@toolshed` and `debrief@toolshed` moved here: swap them for `memo@mneme`
  and `debrief@mneme` in one settings change, with the `DEBRIEF_*` variables.
  `/waiting` is now `/debrief`'s Waiting on you.
- `memex@mneme` is now `logbook@mneme`, and its knowledge store is retired.
  `migrate/logbook-dir.sh`, once the release is on main (it checks) and with no
  session running: moves the log and the retro's reports from `~/memex` to
  `~/logbook`, and `~/.cache/memex` to `~/.cache/logbook`; then, in one settings
  change, swap the plugin and the `MEMEX_BACKUP_*` variables for `LOGBOOK_BACKUP_*`.
  `~/memex` keeps only the retired `knowledge/`: delete it once its entries are
  sorted into the owners' notes (the backups keep it).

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
