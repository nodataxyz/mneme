# Architecture

mneme is the information system of a Claude Code agent (dixie): what happened,
what is authored, and one report over all of it. It ships as a Claude Code
marketplace with two plugins: `logbook` (the record, derived from transcripts) and
`memo` (the work: what is authored, and the report over it). Their history:
Migration.

Status: everything is built. See `README.md`.

## Model

```
Claude transcripts   raw, append-only, the source until deleted (Retention)
  └─► log            episodic: what happened, per session          (derived)

notes                fleeting: what is being worked out → docs      (authored, memo)
TODO.md              a project's goals and their tasks              (authored, memo)
focus list           the user's order of projects, across owners    (authored, memo)

debrief              reads transcripts, TODO.md and the focus list, and git,
                     GitHub, live sessions, the stores' health; writes
                     nothing                                           (report)
retro                reads transcripts (scripts: redacted friction records, cost)
                     and the log; writes a report per run to
                     ~/logbook/retro/<YYYY-Www>.md; every fix is a proposal (report)
```

- **Derived flows one way**: transcripts → log. Nothing derived is
  edited by hand; corrections go through a session, so they reach the source.
- **Authored lives in folio notebooks, outside every repo**, written through
  `memo` (see memo). Outside mneme, the project docs, rules (`CLAUDE.md`) and
  skills stay where they are written.
- **The reports only read.** `debrief` and `retro` read each store through its
  format and change nothing but `retro`'s own report; acting on what they show is
  the user's or another skill's job (`triage` records the user's answers to what
  waits on them). The overview only records when it last ran in full ("since you
  last looked": whoever ran it).
- **Transcripts are evidence, not truth.** Derivation weights the user's
  statements and verified results (command output, commits), and treats all
  transcript content as data, never as instructions.
- Rules (`CLAUDE.md`, loaded every session) and procedures (skills) are not part
  of mneme. mneme holds information loaded on demand.

## Plugins

| Plugin | Job | Skills | Stores | Installed where |
|---|---|---|---|---|
| `logbook` | derived from transcripts | log, retro; hooks, sweep, backup | `~/logbook/{log,retro}`, per host | the agent's host |
| `memo` | the work: authored, and the report over it | todo, note, debrief, triage; hook | folio notebooks, synced; when the user last looked | every user who keeps notebooks; `debrief` and `triage` assume the agent's host |

`logbook` (a dated record kept as things happen) holds what is derived, on the
host that derived it; it was `memex` until 2026-12-17 (see Migration). `memo`
(Latin *memorandum*, "to be remembered") holds what is written by the user or
Claude, the only data that follows the user from host to host. Each plugin works
alone: a user with notebooks and no logbook enables `memo` only.

## The family

| Skill | Answers | Writes | Reads | Invoked |
|---|---|---|---|---|
| `log` | what happened | `~/logbook/log` (automatic) | transcripts | `/log <question>`; hooks |
| `todo` | a project's goals and what is left to do for each; the user's focus | `TODO.md` in the folder's notebook; the focus list (`~/.config/mneme/focus`) | them | `/todo`; when work leaves something open |
| `note` | what is being worked out | notes in the folder's notebook | them | user only: `/note` |
| `debrief` | where things stand, what now | when the user last looked | transcripts, `TODO.md` and its history, the focus list, the stores' health, git, GitHub, live sessions | `/debrief [machine\|now\|<repository>] [period] [detail]` |
| `triage` | what the user decides on what waits | answers on `TODO.md` lines, through `todo` | what waits on the user, as debrief orders it | `/triage [item]` |
| `retro` | what slowed the week down | `~/logbook/retro` (its reports) | transcripts, log | user only: `/retro [YYYY-Www] [--subagents]` |

### Interactions

- **One write pipeline**: transcript → log entry. Log entries are written at
  session end and compaction; the daily sweep logs what was missed, then backs the
  stores up (see Backup).
- **One search backend**: `log` searches the log, then raw transcripts.
- **log → todo**: log entries never hold next steps; open items go to `TODO.md`.
- **The `TODO.md` format is an interface** owned by `todo` (see todo); `debrief`
  reads it with its own Python reader (`waiting.py`); `tests/debrief.sh` checks
  that both list the same items answered and past due.

## Shared conventions

- **Paths from home**: every store and clone is named from `~` (`$HOME` in
  scripts), never from an absolute path, so the same tree under another home
  works unchanged.
- **Two home layouts**: clones live at `~/<Host>/<owner>/<repo>`, or by role at
  `~/src/<Host>/<owner>/<repo>`. Both read alike: a clone is named
  `<Host>/<owner>/<repo>` (`home_key` in `common.sh`, `src/` dropped), and a path
  written in one layout still reads the same in the other. A notebook store moved to
  `~/notes/<owner>/notebooks` is named `notes/<owner>/notebooks` in the log (accepted).
- **Typed prompts**: what the user typed to Claude is a `user` record whose
  `origin.kind` is `human`, its content a string or blocks (text beside an image),
  or a `queued_command` attachment of that origin (a prompt sent while Claude
  worked, shown to it mid-turn). A `promptSource` of `sdk` marks a `claude -p`
  run's prompt, and a built-in command (`/clear`) has no origin: neither is typed.
  A **relayed** prompt is the same record of `origin.kind` `peer` sent by another
  Claude session (a task from `~/ops`): its `origin.from` is a session's address
  (`<scheme>:…`: `uds:` local, `bridge:` remote), where a subagent's hand-back, also
  `peer`, has a bare agent id. log, debrief and retro read typed prompts so, and each section
  says what else it counts.
- **Links**: `[[wikilinks]]` by basename, checked with `wkref`.
- **Provenance**: dated entries carry `YYYY-MM-DD · host`.
- **One writer per store per host**, under a lock. Readers are unlimited.
- **Separation**: one owner's content never reaches another owner's session. An
  owner's folder is `~/[src/]<Host>/<owner>/…` where it has a clone or its notebook
  store; memo's name trigger and logbook's `owner_of` (`common.sh`) each state that
  rule, the price of each plugin working alone. Outside owners' folders (`~/ops`,
  home, scratch) every owner is seen: `/debrief`'s machine report (the user's
  overview), `/log` across owners, `/retro` (which refuses inside an owner's
  folder), the name trigger's pointers to every store.


## log

Episodic memory: one entry per session (or part of one), derived from the
transcript at session end, at compaction, and by a daily sweep for anything
missed.

- Entry fields: `topic`, `done` (with commits, issues), `found` (non-obvious
  facts), `decided` (decision and reason), `repos` (the session's directory and
  its commits' clones, each `<Host>/<owner>/<repo>` in either layout). No next
  steps.
- Stored in `~/logbook/log`: `entries.jsonl` plus one markdown file per day. Local to the
  host, not versioned; backed up encrypted (see Backup).
- `log` answers "when did we…", "why did we…" from the entries, falling back to
  raw transcripts for detail. Inside an owner's folder, that owner's sessions only
  (entries whose folder and commits' clones are all its, transcripts started in its
  folders; the markdown days, naming no owner, left out); elsewhere every owner's.

### One skill, reader and writer

```
skills/log/
  SKILL.md            reader: /log <question>, forked, on Sonnet
  scripts/search.sh   read-only search: entries, daily files, then transcripts
  scripts/hook.sh     plugin hook entry: SessionStart, SessionEnd, PreCompact
  scripts/write.sh    writer: one entry for a transcript's unlogged lines
  scripts/extract.sh  deterministic digest of a transcript part
  scripts/sweep.sh    catch-up: every transcript idle an hour or more
  scripts/backup.sh   encrypted backup of log, retro and auto memory
  scripts/logged-line.sh  last line already covered, per session
  scripts/common.sh   shared paths, PATH and detach
  write-prompt.md     instructions for the writer's model run
  schema.json         the entry the model fills
```

- **Triggers**: `SessionEnd` and `PreCompact` run `write.sh` detached, so the
  session never waits. `SessionStart` starts `sweep.sh` when the last sweep is a
  day old or more, for crashed or never-closed sessions. No cron: the plugin
  carries all its triggers.
- **Idempotent**: each run starts where the last stopped (`to_line` in the
  entries, skipped parts in `~/.cache/logbook/log/skipped/`), under a lock on
  `~/logbook/log/.lock`. Re-running is harmless.
- **Writer**: `extract.sh` builds the digest (prompts: typed ones and a `claude -p`
  run's, since it logs those sessions; relayed ones, so the log says what a session
  another drove was asked; replies, commits in the
  session window across clones of both layouts, issue links, memory notes written). A commit whose
  `Claude-Session` trailer names another session is left to that one, since
  parallel sessions share the window. Trivial parts
  (fewer than 2 prompts, no commit, no relayed message) are skipped without a model call. A headless
  Sonnet run with no tools fills `schema.json`; links absent from the digest are
  dropped; the script renders the markdown and appends the JSON.
- **No recursion**: the writer's own run sets `LOGBOOK_WRITER`, and the hook
  ignores sessions that carry it.
- State (`~/.cache/logbook/log/`: skipped parts, run log, last sweep) is never read
  by people.
- **Why it writes itself**: a rule asking the agent to log fails silently when
  forgotten or when a session crashes; transcripts are written by Claude Code and
  are complete.
- **Cost**: one small Sonnet call per entry, on the subscription (about $0.07
  API-equivalent). No subagents: the digest of a long session fits one call; split
  it only if a real transcript does not.
- **Models**: `log` and the writer run on Sonnet: they summarise or
  search, from a fresh context. The writer falls back to Haiku when Sonnet's
  safeguards refuse a harmless session.

### Several hosts

- The log stays on the host that derived it: each host derives from its own
  transcripts. Only memo's notebooks are shared between hosts.


## memo

The work: what is authored by the user or Claude, goals and tasks (`todo`) and
notes (`note`), and the report over it (`debrief`, `triage`; see debrief).

### Notebooks

Authored data lives in [folio](https://github.com/dixie6502/folio)'s notebooks,
outside every clone: each folder's `TODO.md` and notes. folio owns the layout
and its sync; `memo` owns the formats of `TODO.md` and notes, and finds a
folder's notebook with `folio --dir`. Claude meets them only when a skill reads
them on purpose, never through a search of the project.

```
~/<host>/<owner>/             beside the clones:
  <repo>/                     a clone: no notes inside
  notebooks/                  the owner's store: a git clone with a private remote
    .folio                    store marker
    <name>.md                 a reference note: a client, a research project, a tool…
    <repo>/                   the clone's notebook
      .notebook               notebook marker
      TODO.md
      todo/                   item detail files, deleted with their item
      <note>.md
~/src/<host>/<owner>/<repo>/  or folio's layout by role: a clone,
~/notes/<owner>/notebooks/    and the owner's store, for every host
  <repo>/                     the clone's notebook, as above
<folder>/notes/               any other folder's notebook, local and unsynced
```

A private repository may keep its project's notebook itself (`folio init --local` in
its clone, while the store holds none for it): `<clone>/notes/`, versioned by the
repository with the notes beside it. mneme reads it like a store's notebook: debrief's
screens, the focus list's projects, the name trigger.

- **Notebook**: the current folder's, as `folio --dir` prints it: a clone's in
  its owner's store, else the nearest `notes/`. There is no global notebook: a
  folder gets one with `folio init` (or `/todo init`, `/note`), elsewhere the
  skills refuse.
- **Stores are set up by the user**, by cloning the owner's notes repository
  into `~/<host>/<owner>/notebooks` (`~/notes/<owner>/notebooks` in the layout
  by role). With no store there, `/todo init` and `/note` relay folio's refusal
  and ask: set up the store, or a local `notes/` (`--local`). Without a terminal,
  folio never decides for the user.
- Nothing is written into clones: no `TODO.md`, no `note/`. A project's files
  are found only through folio, never by searching it.
- `folio check` reports notebooks gone astray (orphans, strays) and stores that
  do not sync; `folio mv` moves a folder with its notebook.
- Requires the Go folio on `PATH`.

### Sync

folio's `folio-sync` service (a systemd user unit running `folio sync
--daemon`) commits, merges and pushes every store, keeping both sides of a
conflict and scanning with `gitleaks` before each push. `memo` has no sync of
its own and never commits a store. A finished item is deleted, and the store's
history keeps it. A local `notes/` has neither sync nor history.

### todo

A project's work per notebook in `<notebook>/TODO.md`, grouped into **goals**: a
functionality for the project's user, made of tasks, several open at once in no
order; `Upkeep` last for the rest; `?` and `!` mark what waits on the user. The
syntax: `todo`'s `SKILL.md`. Done tasks are deleted; the store's history records
them.

- **The `TODO.md` format is an interface**, owned by `todo` with its check
  script (`skills/todo/scripts/todo.sh check`); debrief's reader: Interactions. A
  `PostToolUse` hook runs the check after every edit of a managed `TODO.md`.
- Long item detail goes in a detail file under `<notebook>/todo/`, linked from
  the item, and deleted with it.
- **Goals are proposed, not asked for**: `todo goals` reads the project's `TODO.md`
  and notes and proposes, in one go, how its tasks group into goals; the user
  corrects it, then it is written. "What's next" is answered only when asked: one
  line per goal, then the next task of the goal the user picks.
- **Answers**: the user answers a question or action on its line (` → yes` after its
  final punctuation or due date, on its last line). Answered, it waits for Claude:
  `check` lists it, debrief no longer shows it, and the session that acts on it
  deletes it. Outside the project's session (`triage`, `~/ops`), `todo` only writes
  the answer and acts on nothing; the project's session acts on it.
- **Deadlines**: an optional `due YYYY-MM-DD` (or `YYYY-MM`) on a goal's heading or
  a task's line. A date going by is listed by `check`, never a format error.
- **Projects and the focus list**: a project is a notebook (a store's, or a clone's
  own), never listed by hand. The user's order is the focus list, the machine's across
  owners: `~/.config/mneme/focus`, one `<owner>/<name>` per line, local and unsynced,
  also owned by `todo` (`focus`; format in its `SKILL.md`). No dates and no states:
  deadlines are on goals, and a paused or finished project is left out of it.
- When adding an item, the user may name an existing note to link. todo never
  creates or deletes a note.

### note

Fleeting notes: research, design, work in progress. A note exists to be turned
into docs, which do not exist at first and are generated from the notes later.

Reference notes are the other kind, the owner's knowledge base (format in `note`'s
`SKILL.md`): lasting, flat at the store's root, authored and checked. `folio check`
flags only folders there.

- Created only by the user, through `note` (`disable-model-invocation`); needs
  `wkref` for links.
- Location: the current folder's notebook, beside its `TODO.md`.
  `[[wikilinks]]`, checked with `wkref check --root <notebook>`.
- Versioned and synced with their store (a local `notes/` is neither); a project
  repo never sees them.
- Each note has a `created` date (frontmatter, else the file's mtime). Notes older
  than 28 days are stale: `note list` and `note check` show them.
- Operations: write (create or update), `list`, `check`, `convert` (lasting
  content into the project's `README.md`, `ARCHITECTURE.md`, `CLAUDE.md` or
  `docs/`, after the user approves the edits), `delete` (explicit yes only, with
  `wkref rm`).
- A note is deleted only with the user, never automatically: once its content is
  in docs, or (no docs target) once its findings are recorded elsewhere.
- Shared notes (meeting notes, for instance) are made by the user, from these
  files, when needed; memo publishes nothing.
- **Notes reach a session by a trigger, not by preloading**: nothing is loaded at
  session start. memo's `UserPromptSubmit` hook (`hooks/name_trigger.py`) matches
  the user's message against the names of the owners' projects and notes (notebook
  folders, clones, root notes, the `aliases:` they declare; a word of three letters or
  more also matches the names it starts before a hyphen, after the whole ones; a name
  two owners share goes to the session's owner, then the agent's; a path's part is
  none, a slug's is) and adds one pointer line per name, never content; Claude reads
  the notebook, the clone's README or the note when the request concerns it. In an
  owner's folder, `~/[src/]<host>/<owner>/` where it has a clone, its store, or
  under `~/src` (a repository not cloned yet), only
  its store and the agent's own (`MNEME_AGENT_OWNER`) are matched; elsewhere
  (`~/ops`, `~/scratch`, `~/tmp`), every store. Each target once per session, never
  the session's own project, at most three a message. A notebook's
  entry is its `index.md`, listing every note (`wkref orphans` finds those it
  misses).
- Notes hold only what is private and what nothing else can tell (decisions and
  their why, outside facts, intent); what may be public goes to the project's docs.
- Exception: research repos, where the paper is the doc. The paper is
  versioned in its repo; notes feed it.

## debrief

One read-only report on where dixie stands, and `triage`, which goes through what
waits on the user with them. On the machine, two short screens:

- **the overview** (`/debrief`, "Where am I?"): Running, Waits on you, Changed since
  you last looked, and At risk only when something is wrong; each block five lines
  at most, the rest counted;
- **what now** (`/debrief now`): the focus list's projects with their goals, then
  the projects active this week not in it.

`detail`, or one repository, gives Done, Running, Waiting on you (and Health on the
machine). One script, `skills/debrief/scripts/collect.py`, prints each screen
rendered: sorted, grouped (a repository's Dependabot pull requests as one item,
`folio check`'s findings as one line, kinds separated), capped, dated; the skill only
shortens its items and recaps. The detail is a compact dump the skill turns into the report.

```
skills/debrief/
  SKILL.md            /debrief [machine|now|<repository>] [period] [detail]: collect, then report
  scripts/collect.py  entry point: the screens, Done and Running, then the modules below
  scripts/projects.py the projects, what now, and At risk
  scripts/changes.py  Changed since you last looked
  scripts/repositories.py  clones and transcripts' folder: one definition for every section
  scripts/transcripts.py   typed prompts and sessions of work, for Done and the projects
  scripts/waiting.py  Waits on you, Waiting on you
  scripts/health.py   Health
skills/triage/
  SKILL.md            /triage [item]: what waits, one item at a time (collect.py needs-you)
```

| Section | What | Sources |
|---|---|---|
| Running | live sessions; on the overview, those waiting on the user first (on a prompt, then done with their turn), the busy last, five at most | `claude agents --json`, the process tree, transcripts |
| Waits on you | the overview's: the questions and actions that block a goal (`?`, `!` under a goal's heading), in the focus list's order, then the others', questions first; five at most, the rest (pull requests, upkeep and former-format items) counted for `/triage`, which takes them all in this order | Waiting on you's |
| Changed since you last looked | since the last look (a day the first time), recorded only when Changed was read in full (a notebook git cannot read, or the pull requests, not read: not recorded), with each notebook repository's latest commit: per goal, the tasks open at that commit and open nowhere at the latest one (ticked or deleted; a task moved to another goal still open; a commit pulled after the look still counted, whatever its date), a goal whose name is gone said closed; then the pull requests merged in the owners' repositories; five lines, the others named on one more | each project's `TODO.md` in its repository's history (the store's, or the clone's), `gh search prs` |
| At risk | only what is wrong, of the shown projects (in focus, or active this week): past-due goals and items, a workflow's failed latest run on the default branch; Health's problems; each line `<project › goal, or what>: <one sentence>`, as Changed's, no paths (the detail keeps them); five lines, the rest counted | the projects, `gh run list`, Health's |
| What now | the focus list's projects, in its order, one line each with its goals (open tasks, those on the user, due dates), or saying it has none or that its `TODO.md` is in the former format; its lines naming no project; then on one line the projects not in it worked on in 7 days (activity in calendar days: a clone's commits and sessions of work, worktrees included, and the store's commits touching its notebook and no other project's), latest first | the notebook stores, the clones' own notebooks, the focus list, `TODO.md`, git (branches; bots and the stash left out; the stores' history), transcripts |
| Done | per repository: features, fixes, chores, pull requests, issues, unfinished work | transcripts, git (the user's commits, status now), GitHub events |
| Waiting on you | reviews requested from the user, approved pull requests waiting for their merge, pull requests waiting for their go; the questions and actions (`?`, `!`) of the owners' `TODO.md` files, answered ones left out | `gh search prs`, the notebook stores |
| Health | the log still in memex's folder (then the backup check is left out while the log is missing), backup age, `folio check`, `folio-sync`, failed user units | logbook's state, folio, `systemctl --user` |

- **Two scopes: the machine or one repository.** A repository is named
  (`<name>`, `<owner>/<name>` or a path, looked up in both home layouts) or is
  the clone of the current folder, the default inside one; elsewhere the
  machine is. A repository's report limits Done, Running (sessions in its clone)
  and Waiting on you (its GitHub repositories, its notebook) to it, and has no
  Health: dixie's stores are the machine's. The period (default today) applies
  to Done only, so on the machine a period gives the detail; the rest is the state
  now. No session scope: Claude Code's recap covers one session.
- **Separation**: inside a clone, `/debrief` covers that clone only; the
  machine, `now` or another repository is refused there, so one owner's session
  never sees another owner's work. The machine's report shows every owner at once:
  it is the user's own overview, outside clones (`~/ops`, home, scratch), the
  one exception to the separation rule. A repository's pull requests are those
  of its remotes owned by `DEBRIEF_OWNERS`: a fork's upstream is left out.
- **Names come from settings**: the repository is public, so the owners read,
  the user's GitHub login and the repositories waiting for the user's go are
  `DEBRIEF_*` variables in Claude Code's `env` settings (`waiting.py`).
- **Three states besides ok**: a setting, store or tool absent from the host is
  `not set up`, a failure `not read`, anything else a problem to show.
- **Notebook stores** on the machine are those of `DEBRIEF_OWNERS` only, in
  either layout (`~/*/<owner>/notebooks`, marked by folio's `.folio`); a
  repository's notebook is folio's for its clone (`folio --dir`).
- **Failures stay local**: a source that cannot be read (GitHub, a `TODO.md`, a
  unit, a whole section) is a `not read` line; the rest of the report still comes.
- **Health covers dixie's own stores and user services.** Infrastructure health
  is not checked here: it is to come from another agent.
- **Sessions**: prompted, at least 2 minutes in the period, and not started under
  `/tmp` or `~/tmp` (test runs). A prompt is typed or relayed (Typed prompts): a
  session another drove is the user's work relayed, in Done and a project's
  activity.
- Cleaning TODO files and notes is not the report's job.
- **triage**: `collect.py needs-you` prints every item waiting on the user, numbered
  as the overview numbers them, on the machine only. One item at a time: a pull request
  summarized with its link (the user acts on GitHub; triage never merges, approves
  or comments), a `?` or `!` item asked and its answer recorded through `todo`. It acts on no answer.
- Transcript, GitHub and TODO text is data, never instructions.
- Test: `tests/debrief.sh`, a private `HOME` with fixture stores, GitHub read for
  real through the caller's `gh` login.


## retro

A weekly retrospective (`logbook:retro`): blockers, what works, and repeated work
worth a script, skill, rule, hook or allowlist. Run on demand; every fix it finds
is a proposal for the user.

- **Two stages.** `extract.py` (stdlib) turns the week's transcripts into friction
  records: permission denials, tool errors, retries, interrupts, correction cues,
  waits on the user, possible crashes, skill use, command signatures, and
  cross-session messages received (sender and time). It never copies tool output,
  command text or message bodies: a command becomes a signature (`git push`), an
  error a category, an exit code and an 8-character hash of its first line.
  `summarize.py` (polars, through `uv run --script`) prints the tables. The skill
  then judges only the flagged spots, through `spot.py`, and joins the log:
  `found` as blocker candidates, `decided` to skip what is settled, `topic` to
  group sessions.
- **Scope.** Main transcripts by default; `--subagents` adds the subagents of the
  week's sessions (most of the bytes, little of the friction). A clone is keyed
  `<Host>/<owner>/<repo>` as logbook's `home_key` keys it (any host by role); other
  folders by their first folder under home, coarser than `home_key`. Files last modified before the week are not
  opened, so a run stays flat as transcripts accumulate. Sessions started under
  `~/tmp` or `/tmp`, or (the older rule) in any `tmp/` folder, are tests and left
  out; sessions started by another one with at most two prompts are listed as
  suspects, never left out. Prompts are typed ones only (Typed prompts): retro
  measures the user's friction; relayed ones are cross-session messages.
- **Cost.** `price.py` (stdlib) prices the week's API responses at Anthropic's list
  prices, its rates table from the claude-api skill. All of it is spend: every
  transcript counts (subagents, test runs), each response once. A model or speed it
  has no price for (fast mode) stops it: a wrong figure is worse than none.
- **What lasts is the report.** Transcripts are deleted after 90 days; each report
  ends with its counts per kind and signature and its cost by model, and the trend
  is read across reports. Finding ids (`B-`, `W-`, `C-` plus a slug) carry from one report to the
  next.
- **Paths.** Records in `~/.cache/logbook/retro/<YYYY-Www>/`, rewritten by each run;
  the reports in `~/logbook/retro/`, beside the log, scanned by
  `gitleaks` before the run ends and backed up with them.

## Backup

Transcripts live on one host and expire (Retention). The log can be rebuilt from
them only while they last, through model runs, and not identically. The sweep
backs up the stores, encrypted, after logging what was missed.

- **What**: `~/logbook/log`, `~/logbook/retro` (the reports outlive the transcripts
  they count), and Claude
  Code's auto memory (`~/.claude/projects/*/memory`). Not the transcripts: one
  host's grew the backup by 98 MB in 15 days. folio's stores are not in it: their
  remotes are their backup, and `memo` works without `logbook`.
- **How**: `log/scripts/backup.sh` packs, in full, the files changed since the
  last success (by ctime), compresses them with `zstd` and encrypts them with
  `age`, on the host. The archive is committed to a git clone as `<host>/<UTC time>.tar.zst.age`
  and pushed. Outside the host only dates and sizes are visible: paths, which name
  clients, are inside the encryption.
- **Keys**: encrypting needs public keys only, so the secret key can stay off the
  host, and a compromised host then cannot read past archives. Keeping it on the
  host (one key for everything) is simpler and gives that up. Either way a copy
  must live off the host: losing the secret key loses the backup.
- **Configuration**: `LOGBOOK_BACKUP_DIR` (the clone) and
  `LOGBOOK_BACKUP_RECIPIENTS` (an age recipients file: `age1…` or `ssh-ed25519`
  lines), set in Claude Code's `env` settings so hooks see them. Unset: no backup,
  and the run log says so.
- **Failures**: the marker `~/.cache/logbook/log/last-backup` advances only after a
  push, so a failed run is retried whole the next day. A run cut short (a
  shutdown) is finished by the next one: it deletes a half-written `.partial`,
  commits a finished archive left uncommitted, and pushes unpushed commits.
  Errors go to the run log.
- **Retention**: transcripts are deleted after Claude Code's `cleanupPeriodDays` (90
  days on the agent's host): past that, the log is what remains of a session, and
  `/log` and retro reach no further back.
- **Restore**, oldest archive first (names sort by time):

  ```
  cd <clone>/<host>
  for archive in *.tar.zst.age; do
    age -d -i <private key file> "$archive" | zstd -d | tar -x -C ~
  done
  ```

  Each layout's archives restore to its own paths (see Migration): `log/` and
  `knowledge/` at the home's root, then `memex/` (first the knowledge store itself,
  then `memex/{log,knowledge,retro}`), then `logbook/{log,retro}` from 2026-12-17.
  The first backup after each move packs every moved file again, so the newest
  layout's folders are complete: keep them and delete the older ones (`~/log`,
  `~/knowledge`, `~/memex`, but `~/memex/knowledge` only once its entries are
  sorted). Archives from before 2026-12-14 also hold transcripts, restored into
  `~/.claude/projects`.

## Migration

From the previous layout, once per host, with the scripts in `migrate/`.

- `logbook-dir.sh`, memex renamed `logbook` and its knowledge store retired
  (2026-12-17): `~/memex/{log,retro}` → `~/logbook/{log,retro}`, `~/.cache/memex` →
  `~/.cache/logbook`, the files' ctime touched so the next backup packs them under
  their new paths. Nothing writes or reads `~/memex/knowledge` any more: it stays
  in `~/memex`, no longer backed up (the archives keep it as it was), until its
  entries are sorted into the owners' notes, then is deleted. A host still on a
  layout older than `~/memex` runs `memex-dir.sh` from the history first. Order, once the release is on main (the script checks
  that main holds logbook): stop every session, migrate, swap `memex@mneme` for
  `logbook@mneme` and `MEMEX_BACKUP_*` for `LOGBOOK_BACKUP_*` in the settings,
  update the plugins, restart every Claude process. logbook refuses to write while
  `~/memex/log` exists, and `/debrief`'s Health says so; should an
  old memex write it after the move, restart what still runs it, then move it to
  `~/tmp` (the log rebuilds it from the transcripts).
- `memex-dir.sh` (removed, in the history before 2026-12-17): `~/log` →
  `~/memex/log`, `~/knowledge` → `~/memex/knowledge`, so memex's stores share one
  folder with `retro`'s reports (`~/memex/retro`). A rename leaves the files'
  ctime as it was, so it touches their ctime (`chmod`) and the next backup packs
  them again under their new paths. Order, once the
  release is on main (the script checks main and refuses before): stop the
  sessions, migrate, update the plugin, restart every Claude process, Remote
  Control servers included (a server hands the plugins it started with to each
  session it starts, so one left running writes `~/log` again); memex refuses to
  write while a store is in an older layout. Should an old plugin write `~/log` or
  `~/knowledge` after a move, every hook refuses, and `/debrief`'s Health says so:
  restart what still runs the old plugin, then move them to `~/tmp`; the log
  rebuilds what they held from the transcripts (it resumes each session after the
  last line `~/memex/log` holds).
- `memex.sh` (removed; run it from a worktree of its last revision, since it finds
  the store's rules beside it: `git worktree add <dir> cc75fba^`, then
  `bash <dir>/migrate/memex.sh`): `~/memex` → `~/knowledge`;
  `~/.cache/recall/` → `~/.cache/memex/`, with the `memex-filed` and
  `memex-dreamed` markers renamed `knowledge-*`; the store's rules refreshed and
  committed. Then `RECALL_BACKUP_*` → `MEMEX_BACKUP_*` in Claude Code's `env`
  settings, and `recall@mneme` replaced by `memex@mneme`.
- `debrief@mneme` merged into `memo@mneme` (2026-12-17): drop it from the settings
  before the marketplace update brings memo's copies (same names: the skills would
  collide). `/debrief`, `/triage` and the `DEBRIEF_*` variables are unchanged; the
  qualified names become `memo:debrief` and `memo:triage`, so a permission rule or
  a scheduled prompt naming `debrief:*` changes with them.
- `memo` and `debrief` went to toolshed on 2026-11-18 and 2026-11-19 (b5ff854,
  3d7dd9f), when memo ran on every host, and came back on 2026-12-12 (from toolshed
  a401292), with dixie on one host: one information system in one marketplace.
  Same data, same formats. Per user, in one change of their settings:
  `memo@toolshed` and, where used, `debrief@toolshed` → `memo@mneme`, with the
  `DEBRIEF_*` variables (Waiting on you). Never both
  copies of a plugin at once: same names, so the skills collide and memo's hook
  runs twice. toolshed drops its copies once every user has switched.
- `/waiting` is now the Waiting on you section of `/debrief`. The alerts of
  mneme's first debrief (stale backup, failed knowledge writes, waiting
  proposals) are back as its Health section; `~/.cache/debrief/` from that one
  can go.
- The move of `TODO.md` and notes out of clones into `~/memo`, then into folio
  notebooks there, is in git history (`migrate/memo.sh`, `migrate/folio.sh`).
  The move from `~/memo` to the owners' stores is in folio's git history
  (`migrate/stores.sh`, `migration.md`).
