# Architecture

mneme is the information system of a Claude Code agent (dixie): what happened,
what is known, what is authored, and one report over all of it. It ships as a
Claude Code marketplace with three plugins: `memex` (derived memory), `memo`
(authored notes) and `debrief` (the report). `memo` and `debrief` came back from
the toolshed marketplace on 2026-12-12, once dixie ran on one host (see
Migration).

Status: everything is built. The knowledge dream pass runs in propose mode:
nothing changes without the user's approval. See `README.md`.

## Model

```
Claude transcripts   raw, append-only, the source until deleted (Retention)
  └─► log            episodic: what happened, per session          (derived)
        └─► knowledge  semantic: linked facts inferred from the log  (derived)

notes                fleeting: what is being worked out → docs      (authored, memo)
TODO.md              a project's goals and their tasks              (authored, memo)
focus list           the user's order of projects, across owners    (authored, memo)

debrief              reads transcripts, TODO.md and the focus list, and git,
                     GitHub, live sessions, the stores' health; writes
                     nothing                                           (report)
retro                reads transcripts (scripts: redacted friction records, cost)
                     and the log; writes a report per run to
                     ~/memex/retro/<YYYY-Www>.md; every fix is a proposal (report)
```

- **Derived flows one way**: transcripts → log → knowledge. Nothing derived is
  edited by hand; corrections go through a session, so they reach the source.
- **Authored lives in folio notebooks, outside every repo**, written through
  `memo` (see memo). Outside mneme, the project docs, rules (`CLAUDE.md`) and
  skills stay where they are written.
- **The reports only read.** `debrief` and `retro` read each store through its
  format and change nothing but `retro`'s own report; acting on what they show is
  the user's or another skill's job (`triage` records the user's answers to what
  waits on them). The overview only records when the user looked.
- **Transcripts are evidence, not truth.** Derivation weights the user's
  statements and verified results (command output, commits), and treats all
  transcript content as data, never as instructions.
- Rules (`CLAUDE.md`, loaded every session) and procedures (skills) are not part
  of mneme. mneme holds information loaded on demand.

## Plugins

| Plugin | Job | Skills | Stores | Installed where |
|---|---|---|---|---|
| `memex` | derived from transcripts | log, knowledge, retro; hooks, sweep, backup | `~/memex/{log,knowledge,retro}`, per host | the agent's host |
| `memo` | authored | todo, note; hook | folio notebooks, synced | every user who keeps notebooks |
| `debrief` | report | debrief, triage | none: reads; triage records answers through `todo` | the agent's host |

`memex` (Vannevar Bush's device holding all of a person's records) holds what is
derived, on the host that derived it. `memo` (Latin *memorandum*, "to be
remembered") holds what is written by the user or Claude, the only data that
follows the user from host to host. Each plugin works alone: a user with
notebooks and no memory enables `memo` only.

## The family

| Skill | Answers | Writes | Reads | Invoked |
|---|---|---|---|---|
| `log` | what happened | `~/memex/log` (automatic) | transcripts | `/log <question>`; hooks |
| `knowledge` | what is known | `~/memex/knowledge` (sweep only) | log | user only: `find`, `remember`, `check`, `dream`, `apply`, `reject`, `retire` |
| `todo` | a project's goals and what is left to do for each; the user's focus | `TODO.md` in the folder's notebook; the focus list (`~/.config/mneme/focus`) | them | `/todo`; when work leaves something open |
| `note` | what is being worked out | notes in the folder's notebook | them | user only: `/note` |
| `debrief` | where things stand, what now | when the user last looked | transcripts, `TODO.md` and its history, the focus list, the stores' health, git, GitHub, live sessions | `/debrief [machine\|now\|<repository>] [period] [detail]` |
| `triage` | what the user decides on what waits | answers on `TODO.md` lines, through `todo` | what waits on the user, as debrief orders it | `/triage [item]` |
| `retro` | what slowed the week down | `~/memex/retro` (its reports) | transcripts, log | user only: `/retro [YYYY-Www] [--subagents]` |

### Interactions

- **One write pipeline**: transcript → log entry → knowledge update. Log entries
  are written at session end and compaction; the daily sweep logs what was missed,
  files the log's new facts into knowledge, then backs the stores up (see Backup).
- **One search backend**: `log` searches the log, then raw transcripts.
  `knowledge find` searches the store first, then calls the same backend.
- **note → knowledge**: no direct path. A note's findings reach knowledge only
  through the log of the session that worked on it.
- **log → todo**: log entries never hold next steps; open items go to `TODO.md`.
- **knowledge → you**: consolidation proposals stay in the knowledge store,
  listed by `/knowledge dream` and counted in `/debrief`'s Waiting on you.
  knowledge writes no `TODO.md`: its global layer has no project.
- **The `TODO.md` format is an interface** owned by memo's `todo` (see todo);
  `debrief` reads it, never copies it.

## Shared conventions

- **Paths from home**: every store and clone is named from `~` (`$HOME` in
  scripts), never from an absolute path, so the same tree under another home
  works unchanged.
- **Two home layouts**: clones live at `~/<Host>/<owner>/<repo>`, or by role at
  `~/src/<Host>/<owner>/<repo>`. Both read alike: a clone is named
  `<Host>/<owner>/<repo>` (`home_key` in `common.sh`, `src/` dropped), and a path
  written in one layout still scopes in the other. A notebook store moved to
  `~/notes/<owner>/notebooks` is named `notes/<owner>/notebooks` in the log (accepted).
- **Scope from the working directory**: for knowledge, the owner of a clone is the
  scope; scratch topics (`~/scratch/<topic>`), test runs (`~/tmp/<topic>`) and home
  are global.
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
- **Separation**: one owner's content never reaches another owner's session.
  One exception: `/debrief`'s machine report, the user's overview, run outside
  clones (`~/ops`, home, scratch; see debrief).


## log

Episodic memory: one entry per session (or part of one), derived from the
transcript at session end, at compaction, and by a daily sweep for anything
missed.

- Entry fields: `topic`, `done` (with commits, issues), `found` (non-obvious
  facts), `decided` (decision and reason), `repos` (the session's directory and
  its commits' clones, each `<Host>/<owner>/<repo>` in either layout). No next
  steps.
- Stored in `~/memex/log`: `entries.jsonl` plus one markdown file per day. Local to the
  host, not versioned; backed up encrypted (see Backup).
- `log` answers "when did we…", "why did we…" from the entries, falling back to
  raw transcripts for detail.
- `found` and `decided` are the input of knowledge.

### One skill, reader and writer

```
skills/log/
  SKILL.md            reader: /log <question>, forked, on Sonnet
  scripts/search.sh   read-only search: entries, daily files, then transcripts
  scripts/hook.sh     plugin hook entry: SessionStart, SessionEnd, PreCompact
  scripts/write.sh    writer: one entry for a transcript's unlogged lines
  scripts/extract.sh  deterministic digest of a transcript part
  scripts/sweep.sh    catch-up: every transcript idle an hour or more
  scripts/backup.sh   encrypted backup of log, knowledge, retro and auto memory
  scripts/logged-line.sh  last line already covered, per session
  scripts/common.sh   shared paths, PATH and detach (log and knowledge scripts)
  write-prompt.md     instructions for the writer's model run
  schema.json         the entry the model fills
```

- **Triggers**: `SessionEnd` and `PreCompact` run `write.sh` detached, so the
  session never waits. `SessionStart` starts `sweep.sh` when the last sweep is a
  day old or more, for crashed or never-closed sessions. No cron: the plugin
  carries all its triggers.
- **Idempotent**: each run starts where the last stopped (`to_line` in the
  entries, skipped parts in `~/.cache/memex/log/skipped/`), under a lock on
  `~/memex/log/.lock`. Re-running is harmless.
- **Writer**: `extract.sh` builds the digest (prompts: typed ones and a `claude -p`
  run's, since it logs those sessions; relayed ones, so the log says what a session
  another drove was asked; replies, commits in the
  session window across clones of both layouts, issue links, memory notes written). A commit whose
  `Claude-Session` trailer names another session is left to that one, since
  parallel sessions share the window. Trivial parts
  (fewer than 2 prompts, no commit, no relayed message) are skipped without a model call. A headless
  Sonnet run with no tools fills `schema.json`; links absent from the digest are
  dropped; the script renders the markdown and appends the JSON.
- **No recursion**: the writer's own run sets `MEMEX_LOG_WRITER`, and the hook
  ignores sessions that carry it.
- State (`~/.cache/memex/log/`: skipped parts, run log, last sweep) is never read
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

## knowledge

Semantic memory: facts inferred from the log, grouped by scope, linked, loaded
only on demand. Purely derived: nothing in it is written by hand or directly by a
session.

### Layout

```
~/memex/knowledge/      local git repo, created by the writer's first run
  .wikijump
  CLAUDE.md             rules of the store
  .dream/proposals.json consolidation proposals and their status
  global/
    global.md           #moc index
    <hostname>.md       one entry per host
  <owner>/              one folder per owner, named as in the clone path
    <owner>.md          #moc index
    <owner>-<slug>.md   one entry per thing, prefixed with the owner
```

- Two layers: **global** (the agent, its hosts, devices, tools; no project) and
  **owner** (one per owner, including the agent's own). No project layer:
  project knowledge belongs in the project's `CLAUDE.md` and docs.
- Facts about a project sit in its owner folder and point to it in `## Paths`.
- Owner entries are named `<owner>-<slug>`: basenames stay unique across the store
  without any layer seeing another's names (global never names an owner).
- Many small entries, one per thing; split one when it outgrows about a screen.
  One `#moc` index per layer, read first by `find`; an owner's index links up to
  `[[global]]`. No root index: it would link down into every owner.
- Flat namespace: basenames unique across the store, so one
  `wkref check --root ~/memex/knowledge` covers all layers.

### Entry format

```markdown
---
created: YYYY-MM-DD
---
# Title

#tag

Current state in a few lines. Rewritten as facts change.

## Facts
- Key facts, current. Related: [[other-entry]]

## Paths
- `~/<path>`: why it matters

## Log
### YYYY-MM-DD · host
- What was found or done, append-only, newest last.
```

The sweep appends to `## Log` and rewrites the summary and `## Facts` from it.

### Links and scope

- **Links point upward only**: owner → global. Global never links to an owner;
  an owner never links to another owner. Checked mechanically.
- Downward navigation is computed: `wkref backlinks`, filtered to the current
  scope.
- The underlying rule, of which the link rule is the checkable part: global
  content never mentions an owner's private matters, and one owner's content
  never reaches another owner's session.
- `find` from a clone of `<owner>` searches that owner and global; from home or
  scratch, global only unless an owner is named.

### Commands

The skill is user-invoked only, forked, on Sonnet; `scripts/knowledge.sh` does the
deterministic parts (`scope`, `init`, `find`, `check`).

- `find <query>`: knowledge (current state), then the log (when, why), then raw
  transcripts, through log's `search.sh`. Current scope only. Read-only.
- `remember <fact>`: the invocation itself is the record. The log's `extract.sh`
  copies the `/knowledge remember` arguments from the transcript into the digest,
  and `write.sh` puts them in the entry's `remember` field verbatim (no model). A
  session part holding one is never skipped. The skill only states the scope and
  flags facts that belong elsewhere.
- `check`: `wkref check`, the upward-link rule, dead paths under `## Paths`,
  orphans (information only).
- `dream [owner]`: the dream proposals of the scope and global, and the track
  record (see Dream); `apply <ids> [why]` and `reject <ids> [why]`: the user's
  decision on them; `retire <entry>`: the user removes an obsolete entry directly.

### Writing

`scripts/file.sh` is the only writer, run at the end of the daily sweep under
`flock ~/memex/knowledge/.lock`. Once a day keeps model runs and commits few; until then
`find` still sees a fresh `remember` through the log search.

- **Source scope = target scope**: an entry's scope is its directory's owner; from
  home or scratch, the single owner of the repos it committed to, else global. Both
  use `knowledge.sh scope`, so only clones (`~/<Host>/<owner>/<repo>` or
  `~/src/<Host>/<owner>/<repo>`) name an owner. An
  entry spanning several owners is not filed (reported in the run log).
- **Which facts**: entries with `found`, `decided` or `remember`, past each scope's
  progress marker (`~/.cache/memex/log/knowledge-filed/<scope>`). Global is filed
  first, so owner layers can link to its new entries.
- **Confined model run**: one headless Sonnet run per layer and batch of 25 items
  (Haiku when Sonnet's safeguards refuse), following `file-prompt.md`. Its working directory is the layer; it may edit only
  there and read only there and in global, so other owners' layers stay out of
  reach. Every `remember` is filed; other facts only if durable. `/debrief`'s
  output is never filed: its machine report holds every owner's items, so the log
  writer leaves it out of entries, and the filer refuses it again.
- **Gate**: names, `wkref check` and upward links pass, and nothing changed
  outside the layer. Pass: commit (local only). Fail, or no answer from the model:
  the attempt (the whole store's changes) goes to `git stash`, the scope retries
  next run, and the run log says why. A batch every model refuses is
  skipped, as the log skips a part both models refuse.
- **Interrupted runs**: a writer cut short (a shutdown mid-edit) leaves the store
  uncommitted. The next writer, holding the lock, moves such changes to `git stash`
  before it starts, so filing and dream never stall on them; `git stash list` keeps them.
- `scripts/writer.sh` holds what the writers share: the lock, the confined model
  run with its Haiku fallback, the outside-the-layer check, commit and stash, the
  model input's base. `knowledge.sh init` commits only the scaffold files it
  creates, so it never commits a hand edit.

### Dream

Consolidation in propose mode: `scripts/dream.sh`, run by the sweep after filing.
Nothing in an entry changes until the user approves a proposal.

- **Propose**: each layer changed since its last dream (marker per layer in
  `~/.cache/memex/log/knowledge-dreamed/`) and with no proposal pending gets one
  read-only model run, following `dream-prompt.md` under `dream-schema.json`. It
  reads the layer (and global, for links) and returns at most 5 proposals: `merge`,
  `split`, `link`, `update` (summary or facts contradicting the entry's own log),
  `index`, `retire` (an entry whose subject no longer exists). Hints computed by the script: orphans, entries over about a screen.
  Each proposal carries the model's confidence (high, medium, low).
- **Store**: `~/memex/knowledge/.dream/proposals.json`, committed with the store: id,
  layer, kind, entries, `into` (merges), a one-line summary, the precise change,
  the confidence, the status (`open`, `approved`, `applied`, `skipped`, `failed`,
  `rejected`), and the user's `decision`, its date and optional `note`.
- **Decide**: `/knowledge dream` lists the scope's proposals; `/knowledge apply
  <ids>` or `/knowledge reject <ids>` is the user's decision, and the only trigger
  for a change. `/knowledge retire <entry>` records an approved retirement the user
  asks for directly.
- **Apply**: in the background, one confined model run per layer
  (`apply-prompt.md`, `apply-schema.json`), editing that layer only. An applied
  merge leaves the absorbed entries to the script, which repoints links to them
  store-wide (dropping repeated and self links from `Related:` lists) and removes
  them. A retirement likewise: the script drops the entry's index lines, removes it
  from `Related:` lists, turns other mentions into plain text, and removes the file. Then the writers' gate: pass, commit; fail, `git stash` and the proposals
  turn `failed`, to approve again or reject. A proposal that no longer fits is
  `skipped` with its reason. An apply cut short (a shutdown) leaves proposals
  `approved`: the next sweep applies them before it dreams.
- **Learning**: every decision is recorded against the model's confidence. The
  next dream of a layer sees that layer's and global's decisions in full (never
  repeating a declined one, learning from the user's notes) and a content-free
  track record across all layers: approvals per kind and confidence.
- **Toward unattended**: approval is required for every kind for now.
  `/knowledge dream` shows the track record and flags a kind as ready once it has
  10 decisions with 90% approved; letting that kind apply without approval is then
  the user's call, a small change to `dream.sh`.
- Models: Sonnet, then Haiku when Sonnet's safeguards refuse a layer.
- A retired entry's history stays in the log, the transcripts and the store's git
  history; whatever still matters is merged instead.

### Several hosts

- The log and knowledge stay on the host that derived them: each host derives
  from its own transcripts. Only memo's notebooks are shared between hosts.
- Cloud and remote sessions have no access to `~/memex/knowledge`.


## memo

Authored information: open items (`todo`) and working notes (`note`), written
by the user or Claude.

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
  script (`skills/todo/scripts/todo.sh check`). Other tools reference it, never
  copy it. A `PostToolUse` hook runs the check after every edit of a managed
  `TODO.md`.
- Long item detail goes in a detail file under `<notebook>/todo/`, linked from
  the item, and deleted with it.
- **Goals are proposed, not asked for**: `todo goals` reads the project's `TODO.md`
  and notes and proposes, in one go, how its tasks group into goals; the user
  corrects it, then it is written. "What's next" is answered only when asked: one
  line per goal, then the next task of the goal the user picks.
- **Answers**: the user answers a question or action on its line (` → yes` after its
  final punctuation or due date, on its last line). Answered, it waits for Claude:
  `check` lists it, debrief no longer shows it, and the session that acts on it
  deletes it.
- **Deadlines**: an optional `due YYYY-MM-DD` (or `YYYY-MM`) on a goal's heading or
  a task's line. A date going by is listed by `check`, never a format error.
- **Projects and the focus list**: a project is a notebook (a store's, or a clone's
  own), never listed by hand. The user's order is the focus list, the machine's across
  owners: `~/.config/mneme/focus`, one `<owner>/<name>` per line, local and unsynced,
  also owned by `todo` (`focus`; format in its `SKILL.md`). No dates and no states:
  deadlines are on goals, and a paused or finished project is left out of it.
- **Answers recorded elsewhere**: outside the project's session (`triage`, `~/ops`),
  `todo` writes the user's answer on the item's line and acts on nothing; the
  project's session acts on it.
- When adding an item, the user may name an existing note to link. todo never
  creates or deletes a note.

### note

Fleeting notes: research, design, work in progress. A note exists to be turned
into docs, which do not exist at first and are generated from the notes later.

Reference notes are the other kind, the owner's knowledge base (format in `note`'s
`SKILL.md`): lasting, flat at the store's root, authored and checked, where memex's
knowledge is derived. `folio check` flags only folders there.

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
  owner's folder, `~/[src/]<host>/<owner>/` where it has a clone (knowledge's
  `scope_of` rule), its store, or under `~/src` (a repository not cloned yet), only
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
`folio check`'s findings by kind), capped, dated; the skill only shortens its items
and recaps. The detail is a compact dump the skill turns into the report.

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
| Waits on you | the overview's: the questions and actions that block a goal (`?`, `!` under a goal's heading), in the focus list's order, then the others', questions first; five at most, the rest (pull requests, knowledge proposals, upkeep and former-format items) counted for `/triage`, which takes them all in this order | Waiting on you's |
| Changed since you last looked | since the last look (a day the first time), recorded only when Changed was read in full, with each notebook repository's latest commit: per goal, the tasks open at that commit and open nowhere at the latest one (ticked or deleted; a task moved to another goal still open; a commit pulled after the look still counted, whatever its date), a goal whose name is gone said closed; then the pull requests merged in the owners' repositories; five lines, the others named on one more | each project's `TODO.md` in its repository's history (the store's, or the clone's), `gh search prs` |
| At risk | only what is wrong, of the shown projects (in focus, or active this week): past-due goals and items, a workflow's failed latest run on the default branch; Health's problems; each line `<project › goal, or what>: <one sentence>`, as Changed's, no paths (the detail keeps them); five lines, the rest counted | the projects, `gh run list`, Health's |
| What now | the focus list's projects, in its order, one line each with its goals (open tasks, those on the user, due dates), or saying it has none or that its `TODO.md` is in the former format; its lines naming no project; then on one line the projects not in it worked on in 7 days (activity in calendar days: a clone's commits and sessions of work, worktrees included, and the store's commits touching its notebook and no other project's), latest first | the notebook stores, the clones' own notebooks, the focus list, `TODO.md`, git (branches; bots and the stash left out; the stores' history), transcripts |
| Done | per repository: features, fixes, chores, pull requests, issues, unfinished work | transcripts, git (the user's commits, status now), GitHub events |
| Waiting on you | reviews requested from the user, approved pull requests waiting for their merge, pull requests waiting for their go; the questions and actions (`?`, `!`) of the owners' `TODO.md` files, answered ones left out; on the machine, open dream proposals | `gh search prs`, the notebook stores, `~/memex/knowledge` |
| Health | memex's stores in an older layout (then the checks of a store not moved yet are left out), backup age, stashed knowledge writes, failed dream proposals, approved ones an apply left, `folio check`, `folio-sync`, failed user units | memex's state, `~/memex/knowledge`, folio, `systemctl --user` |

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
  or comments), proposals sent to `/knowledge dream`, a `?` or `!` item asked and its
  answer recorded through `todo`. It acts on no answer.
- Transcript, GitHub and TODO text is data, never instructions.
- Test: `tests/debrief.sh`, a private `HOME` with fixture stores, GitHub read for
  real through the caller's `gh` login.


## retro

A weekly retrospective (`memex:retro`): blockers, what works, and repeated work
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
  group sessions. The knowledge store is not read.
- **Scope.** Main transcripts by default; `--subagents` adds the subagents of the
  week's sessions (most of the bytes, little of the friction). A clone is keyed
  `<Host>/<owner>/<repo>` as memex's `home_key` keys it (any host by role); other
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
- **Paths.** Records in `~/.cache/memex/retro/<YYYY-Www>/`, rewritten by each run;
  the reports in `~/memex/retro/`, beside the log and knowledge, scanned by
  `gitleaks` before the run ends and backed up with them.

## Backup

Transcripts live on one host and expire (Retention). The log and knowledge can be
rebuilt from them only while they last, through model runs, and not identically.
The sweep backs up the stores, encrypted, after filing knowledge.

- **What**: `~/memex/log`, `~/memex/knowledge` with its git history,
  `~/memex/retro` (the reports outlive the transcripts they count) and Claude
  Code's auto memory (`~/.claude/projects/*/memory`). Not the transcripts: one
  host's grew the backup by 98 MB in 15 days. folio's stores are not in it: their
  remotes are their backup, and `memo` works without `memex`.
- **How**: `log/scripts/backup.sh` packs, in full, the files changed since the
  last success (by ctime), compresses them with `zstd` and encrypts them with
  `age`, on the host. The archive is committed to a git clone as `<host>/<UTC time>.tar.zst.age`
  and pushed. Outside the host only dates and sizes are visible: paths, which name
  clients, are inside the encryption.
- **Keys**: encrypting needs public keys only, so the secret key can stay off the
  host, and a compromised host then cannot read past archives. Keeping it on the
  host (one key for everything) is simpler and gives that up. Either way a copy
  must live off the host: losing the secret key loses the backup.
- **Configuration**: `MEMEX_BACKUP_DIR` (the clone) and
  `MEMEX_BACKUP_RECIPIENTS` (an age recipients file: `age1…` or `ssh-ed25519`
  lines), set in Claude Code's `env` settings so hooks see them. Unset: no backup,
  and the run log says so.
- **Failures**: the marker `~/.cache/memex/log/last-backup` advances only after a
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

  Archives from before the move to `~/memex` (see Migration) hold older layouts:
  `log/` and `knowledge/` at the home's root, or the knowledge store itself at
  `memex/`. The archives after the move hold every store again under
  `memex/{log,knowledge,retro}`: once all are restored, delete `~/log`,
  `~/knowledge` and everything else in `~/memex`. Archives from before 2026-12-14
  also hold transcripts, restored into `~/.claude/projects`.

## Migration

From the previous layout, once per host, with the scripts in `migrate/`.

- `memex-dir.sh`: `~/log` → `~/memex/log`, `~/knowledge` → `~/memex/knowledge`, so
  memex's stores share one folder with `retro`'s reports (`~/memex/retro`). A
  rename leaves the files' ctime as it was, so it touches their ctime (`chmod`)
  and the next backup packs them again under their new paths. Order, once the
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
- `memo` and `debrief` went to toolshed on 2026-11-18 and 2026-11-19 (b5ff854,
  3d7dd9f), when memo ran on every host, and came back on 2026-12-12 (from toolshed
  a401292), with dixie on one host: one information system in one marketplace.
  Same data, same formats. Per user, in one change of their settings:
  `memo@toolshed` → `memo@mneme`, and where used `debrief@toolshed` →
  `debrief@mneme` with the `DEBRIEF_*` variables (Waiting on you). Never both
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
