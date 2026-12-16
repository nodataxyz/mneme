# mneme

A Claude Code marketplace for an agent's information system: what happened (log),
what is known (knowledge), what is authored (open items and notes), and one report
over all of it (debrief).

Design: [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Plugins

| Plugin | Skills | Use |
|---|---|---|
| `memex` | `log`, `knowledge`, `retro` | Memory that writes itself: a session log from transcripts, linked knowledge filed from it, an encrypted backup; `/retro`, a weekly report on what slowed sessions down and what the week cost at API prices |
| `memo` | `todo`, `milestone`, `note` | Each folder's open items in a managed `TODO.md` (`You`, `Now`, `Next`, `Later`, with optional `due` dates) and each owner's project deliverables and deadlines in a `PROJECTS.md`, checked after every edit by a hook; `/milestone <project>`, a project's next milestone set in a discussion, written as a deliverable with tagged tasks; working notes, written only on request, until turned into docs |
| `debrief` | `debrief`, `triage` | `/debrief [machine\|<repository>] [period] [detail]`: one read-only report. On the machine, one screen: Projects (each Active project's milestones, open tasks and tasks done this week), Needs you (pull requests, open knowledge proposals, `You` items), At risk (deadlines, quiet projects, failed CI, Health's problems), Running (live sessions); `detail`, or inside a clone that repository only, gives Done (git, GitHub events, transcripts) instead. `/triage`: Needs you one item at a time, the answers recorded with memo's `/todo` |

Each works alone; enable the ones you want.

## Install

```
claude plugin marketplace add nodataxyz/mneme
claude plugin install memex@mneme     # memory: log, knowledge, retro, backup
claude plugin install memo@mneme      # open items and notes
claude plugin install debrief@mneme   # the report
```

Or in `~/.claude/settings.json`: the marketplace under `extraKnownMarketplaces`
(`{"source": {"source": "github", "repo": "nodataxyz/mneme"}}`) and the plugins
under `enabledPlugins` (`"memo@mneme": true`, …).

`memex` writes its log to `~/memex/log` and its state to `~/.cache/memex/`. It expects
clones at `~/<Host>/<owner>/<repo>`, or `~/src/<Host>/<owner>/<repo>` (code and
notes apart); both layouts give the same scopes and log entries. `retro`
writes its reports to `~/memex/retro` and needs `uv` (its summary runs polars
through `uv run --script`) and `gitleaks`.

Backup (optional, needs `age` and `zstd`): set `MEMEX_BACKUP_DIR` (a git clone to
push encrypted archives to) and `MEMEX_BACKUP_RECIPIENTS` (an age recipients file
holding public keys only) in the `env` of your Claude Code settings. Design and
restore: `ARCHITECTURE.md` › Backup.

`memo` needs [folio](https://github.com/dixie6502/folio) on `PATH` and GNU
`date` (due dates), and `note` needs `wkref` for its links. Every `TODO.md` and note lives in the current
folder's folio notebook, outside the clones: the owner's store
(`~/notes/<owner>/notebooks`, or `~/<Host>/<owner>/notebooks` beside the clones),
or a local `notes/` folder elsewhere. folio's `folio-sync` service syncs the
stores; `memo` never commits. Do not enable it next to another plugin that ships
a `todo` skill: both would manage open items.

`debrief` reads GitHub through `gh` when it is logged in. Its Waiting on you
section needs, in the `env` of your Claude Code settings:

- `DEBRIEF_OWNERS`: the owners whose pull requests and notebook stores it reads,
  separated by spaces; unset, the section says so and reads nothing.
- `DEBRIEF_USER_LOGIN`: your GitHub login, for the reviews requested from you.
  Approved pull requests are listed unless they go into `staging`, where agents
  merge their own.
- `DEBRIEF_GO_REPOSITORIES` (optional): repositories whose every open pull
  request waits for your go.

Its Health section reads what is there (memex's state, `folio`, systemd user
units) and says what is not set up.

Tests: `tests/home-layouts.sh`, `tests/debrief.sh`, `tests/retro.sh`, `tests/memo.sh`
and `tests/sandbox.sh` (also run by `pre-commit`).

## Migrate

Once per host, from the clone (details: `ARCHITECTURE.md` › Migration):

- `memo@toolshed` and `debrief@toolshed` moved here: swap them for `memo@mneme`
  and `debrief@mneme` in one settings change, with the `DEBRIEF_*` variables.
  `/waiting` is now `/debrief`'s Waiting on you.
- `migrate/memex-dir.sh`, once the release is on main (it checks) and with no
  session writing: moves `~/log` and `~/knowledge` under `~/memex`, then the next
  backup packs them again.

## Develop

Load a plugin from the clone for one session, without installing it:

```
claude --plugin-dir ./plugins/<plugin>
```

Check the manifests with `claude plugin validate .`.

To try a change on today's real data without touching it, start the sandbox from a
session in the clone with `/sandbox` (or `.claude/skills/sandbox/scripts/sandbox.sh
start`). It rebuilds `~/tmp/mneme-sandbox/home`, then starts Claude there, in a tmux
session named `mneme-sandbox` with Remote Control. That Claude loads all of
`plugins/` from the working tree, with the installed mneme plugins turned off and
memex's backup unset.

- Copied at each start: `~/notes`, `~/memex` and `~/.cache/memex`. Their git remotes
  still fetch but refuse pushes.
- Linked to the real ones: every other entry of `HOME` (`~/src`, `~/.claude`,
  `~/.config`). Only the data is isolated.
- A plugin change shows in the next sandbox session: `/sandbox stop`, then
  `/sandbox start`.
