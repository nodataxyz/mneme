# Architecture

mneme is the information system of a Claude Code agent (dixie): what happened,
what is authored, and one report over all of it. It ships as a Claude Code
marketplace with two plugins: `logbook` (the record, derived from transcripts) and
`memo` (the work: what is authored, and the report over it). Their history:
Earlier layouts.

Status: everything is built. See `README.md`.

## Model

```
Claude transcripts   raw, append-only, the source until deleted (Retention)
  └─► log            episodic: what happened, per session          (derived)

notes                fleeting: what is being worked out → docs      (authored, memo)
TODO.md              a project's tasks, in goals when wanted        (authored, memo)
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
  waits on them).
- **Transcripts are evidence, not truth.** Derivation weights the user's
  statements and verified results (command output, commits), and treats all
  transcript content as data, never as instructions.
- Rules (`CLAUDE.md`, loaded every session) and procedures (skills) are not part
  of mneme. mneme holds information loaded on demand.

## Plugins

| Plugin | Job | Skills | Stores | Installed where |
|---|---|---|---|---|
| `logbook` | derived from transcripts | log, retro; hooks, sweep, backup | `~/logbook/{log,retro}`, per host | the agent's host |
| `memo` | the work: authored, and the report over it | todo, note, debrief, triage; hooks | folio notebooks, synced | every user who keeps notebooks; `debrief` and `triage` assume the agent's host |

`logbook` (a dated record kept as things happen) holds what is derived, on the
host that derived it. `memo`
(Latin *memorandum*, "to be remembered") holds what is written by the user or
Claude, the only data that follows the user from host to host. Each plugin works
alone: a user with notebooks and no logbook enables `memo` only.

## The family

| Skill | Answers | Writes | Reads | Invoked |
|---|---|---|---|---|
| `log` | what happened | `~/logbook/log` (automatic) | transcripts | `/log <question>`; hooks |
| `todo` | what is left to do in a project, in goals when wanted; the user's focus | `TODO.md` in the folder's notebook; the focus list (`~/.config/mneme/focus`) | them | `/todo`; when work leaves something open |
| `note` | what is being worked out | notes in the folder's notebook | them | `/note`; a session on its own (see note) |
| `debrief` | where things stand, what now | nothing | transcripts, `TODO.md`, the focus list, the milestones, the stores' health, git, GitHub, live sessions | `/debrief [machine\|<repository>] [laptop] [period] [detail]` |
| `triage` | what the user decides on what waits | answers on `TODO.md` lines, through `todo` | what waits on the user, by project, as debrief groups it | `/triage [project]` |
| `retro` | what slowed the week down | `~/logbook/retro` (its reports) | transcripts, log | user only: `/retro [YYYY-Www] [--subagents]` |

### Interactions

- **One write pipeline**: transcript → log entry. Log entries are written at
  session end and compaction; the daily sweep logs what was missed, then backs the
  stores up (see Backup).
- **One search backend**: `log` searches the log, then raw transcripts.
- **log → todo**: log entries never hold next steps; open items go to `TODO.md`.
- **The `TODO.md` format is an interface** owned by `todo` (see todo), stated once in
  memo's `lib/todo_format.py`: `todo.sh init` and `check` run it, `debrief` imports
  it (through `lib_path.py`), so both read every file alike.

## Shared conventions

- **Paths from home**: every store and clone is named from `~` (`$HOME` in
  scripts), never from an absolute path, so the same tree under another home
  works unchanged.
- **Two home layouts**: clones live at `~/<Host>/<owner>/<repo>`, or by role at
  `~/src/<Host>/<owner>/<repo>`. Both read alike: a clone is named
  `<Host>/<owner>/<repo>` (`home_key` in `common.sh`, `src/` dropped), and a path
  written in one layout still reads the same in the other. A notebook store moved to
  `~/notes/<owner>/notebooks` is named `notes/<owner>/notebooks` in the log (accepted).
- **Where stores, clones and notebooks are**: one rule for every memo screen (the name
  trigger, debrief), git-free, in memo's `lib/places.py` (`find_owner`: an owner's
  stores, notebooks, clones and strays, in one call): no copy under `~/tmp` or
  `~/scratch` (test runs, the sandbox, scratch topics) nor under a hidden folder counts;
  a worktree is no clone, a link to a clone is that clone (named by its folder, ranked
  where best found: one linked into `~/src` is `~/src`'s); two clones of one
  `<owner>/<name>` (case included; both layouts, or two hosts) count once, `~/src`'s
  first, a folder before a link, then by path, the other said at risk; a store's
  notebook wins over a clone's own `notes/` of the same name, and both over a store's
  root note (the name trigger, which matches a prompt's words case aside, so pairs a
  notebook with its clone case aside too). logbook (`common.sh`) keeps its own, the
  price of each plugin working alone.
- **Typed prompts**: what the user typed to Claude is a `user` record whose
  `origin.kind` is `human`, its content a string or blocks (text beside an image),
  or a `queued_command` attachment of that origin (a prompt sent while Claude
  worked, shown to it mid-turn). A `promptSource` of `sdk` marks a `claude -p`
  run's prompt, and a built-in command (`/clear`) has no origin: neither is typed.
  A **relayed** prompt is the same record of `origin.kind` `peer` sent by another
  Claude session (a task from `~/ops`): its `origin.from` is a session's address
  (`<scheme>:…`: `uds:` local, `bridge:` remote), where a subagent's hand-back, also
  `peer`, has a bare agent id. log, debrief and retro read typed prompts so, and each section
  says what else it counts; their tests read the same records, `tests/prompts.jsonl`.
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

The work: what is authored by the user or Claude, tasks, in goals when wanted (`todo`), and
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

A project's work per notebook in `<notebook>/TODO.md`: a list of tasks, and, only
when the user asks, **goals** below them: a
functionality for the project's user, made of tasks, several open at once in no
order. Goals are never required; `?` and `!` mark what the user can answer or do now,
`! @laptop` an action the phone cannot do (a convention of the text: the format's code
does not know it). The syntax: `todo`'s `SKILL.md`. Done tasks are deleted; the store's history records
them.

- **The `TODO.md` format is an interface**, owned by `todo`: `lib/todo_format.py`
  writes, reads and checks it (`todo.sh init`, `todo.sh check`), and debrief reads
  it through the same module (Interactions). A
  `PostToolUse` hook runs the check after every edit of a managed `TODO.md`.
- **Titles**: a task's first line is its title, 80 characters at most, its detail under
  it: the screens print titles as they are, no model shortening them. `check` warns,
  never fails: lists written before it hold long ones, each shortened once by its own
  project's session.
- **Misplaced items** are moved by the session that finds them, to another project of the
  same owner only (Separation).
- Long item detail goes in a detail file under `<notebook>/todo/`, linked from
  the item, and deleted with it.
- **Resume notes**: a task interrupted at a session's wrap-up stays first, with a
  `Next: <step>` detail line, and its detail file becomes a resume note (done, branch
  or pull request, what to read first), for `/debrief`, the restart command
  (debrief). The step lives in `TODO.md`, so debrief reads no detail file.
- **Goals are proposed, not asked for, and only when wanted**: on the user's word,
  `todo goals` reads the project's `TODO.md` and notes and proposes, in one go, how
  its tasks group into goals; the user corrects it, then it is written. "What's
  next" is answered only when asked: the first tasks of no goal, then one line per
  goal, if any, and the next task of what the user picks.
- **Answers**: the user answers a question or action on its line (` → yes` after its
  final punctuation or due date, on its last line). Answered, it waits for Claude:
  `check` lists it, debrief no longer shows it, and the session that acts on it
  deletes it. Outside the project's session (`triage`, `~/ops`), `todo` only writes
  the answer and acts on nothing; the project's session acts on it.
- **Deadlines**: an optional `due YYYY-MM-DD` (or `YYYY-MM`) on a goal's heading or
  a task's line. A date going by is listed by `check`, never a format error.
- **The due-date calendar**: `todo.sh ics` writes the open goals and tasks due on a
  day, across the projects of `DEBRIEF_OWNERS`, as one local iCalendar file
  (`~/.local/share/mneme/due.ics`, mode 600, never synced; publishing it is not
  decided); the edit hook rewrites it after every edit of a `TODO.md` or the focus
  list. Its events, UIDs and what it leaves out: `lib/due_calendar.py`.
- **Projects and the focus list**: a project is a notebook (a store's, or a clone's
  own), never listed by hand. The user's order is the focus list, the machine's across
  owners: `~/.config/mneme/focus`, one `<owner>/<name>` per line, local and unsynced,
  also owned by `todo` (`focus`; format in its `SKILL.md`). No dates and no states:
  deadlines are on tasks and goals, and a paused or finished project is left out of it.
- When adding an item, the user may name an existing note to link; adding one
  never creates a note. Finishing one moves what lasts to the project's docs or, through
  `note`, to a note; todo never deletes a note.

### note

Fleeting notes: research, design, work in progress. A note exists to be turned
into docs, which do not exist at first and are generated from the notes later.

Reference notes are the other kind, the owner's knowledge base (format in `note`'s
`SKILL.md`): lasting, flat at the store's root, authored and checked. `folio check`
flags only folders there.

- Written through `note`, by the user's request or by a session on its own: when a
  decision is made, when a plan or finding outlives its task, or when a note is
  contradicted; it updates an existing note before creating one and says what it wrote.
  Converting and deleting stay on the user's word (user, 2026-12-27), as does creating
  a reference note, which lasts. It was user-only
  before: sessions wrote notes all the same, past the skill and its format, and left
  plans in `todo/`, deleted with their task.
- Needs `wkref` for links.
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
- **Notes reach a session by pointers, not by preloading**: no note is loaded at
  session start. A new session (or one cleared) is told its own project's notebook,
  once, by path, and to start with its `index.md`, else its `TODO.md`: a `SessionStart`
  hook (`hooks/own_notebook.py`), which finds it with `folio --dir` as the skills do; it shares its
  record of what a session was told with the name trigger (`lib/pointers.py`).
  Before 2026-12-27 it was told nothing, and few sessions opened their notes. memo's `UserPromptSubmit` hook (`hooks/name_trigger.py`) matches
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
  the session's own project (told at its start), at most three a message. A notebook's
  entry is its `index.md`, listing every note (`wkref orphans` finds those it
  misses).
- Notes hold only what is private and what nothing else can tell (decisions and
  their why, outside facts, intent); what may be public goes to the project's docs.
- Exception: research repos, where the paper is the doc. The paper is
  versioned in its repo; notes feed it.

## debrief

One read-only report on where dixie stands, and `triage`, which goes through what
waits on the user with them. On the machine, **one screen** (`/debrief`), top to bottom:

- **Next**: one step for the user;
- each **milestone** set;
- the **focus projects**, a line per goal with its state in words;
- **In all**: three lines giving the scope, the only place for numbers.

What it holds to (user, 2026-12-28; the former overview, grouped by kind and full of
counts, was "a lot of numbers, more stats than understanding"): goals and milestones stay
visible, each fact shows once, states are words. The script prints it whole and the
skill copies it, no model rewording a line, so it is the same at every run and comes at
once. It is wrapped for the phone (`layout.py`), or for the laptop when the user says so.

`detail`, or one repository, gives Done, Running, Waiting on you (and, on the machine, At
risk in full and Health): a compact dump the skill turns into the report, grouped by the script
(Dependabot's pull requests, Health's problems only, with `folio check`'s fixes).

The script also prints two lists for other skills: `needs-you` for `/triage`, and `ready`
for `/delegate` (the agent's own skill, outside mneme), which is printed as it is too.

```
skills/debrief/
  SKILL.md            /debrief [machine|<repository>] [laptop] [period] [detail]: collect, then report
  scripts/collect.py  entry point: reads the sources, Done and Running, then the modules below
  scripts/screen.py   the machine's screen
  scripts/ready.py    the list for /delegate
  scripts/layout.py   how both are wrapped
  scripts/milestones.py  the milestones set in the reference notes
  scripts/projects.py the projects, and what is at risk
  scripts/repositories.py  clones (lib/places.py, resolved) and transcripts' folder
  scripts/transcripts.py   typed prompts and sessions of work, for Done and the projects
  scripts/waiting.py  Waiting on you, the list for /triage
  scripts/health.py   Health
  scripts/lib_path.py puts lib/ on the path: the TODO.md format (todo_format.py),
                      where stores, clones and notebooks are (places.py), the
                      focus list (focus.py), what a note declares (declarations.py)
skills/triage/
  SKILL.md            /triage [project]: what waits, one project at a time (collect.py needs-you)
```

| Section | What | Sources |
|---|---|---|
| Next | one step: a session stopped at a prompt; else the first action or pull request waiting on the user that they can do from where they are (`@laptop` ones only at the laptop), in the focus list's order, then the other projects'; else the first question; else that nothing from here holds up work, and the first action for the laptop. Said nowhere else on the screen ("the step above") | `claude agents --json`, Waiting on you's |
| Milestone | per milestone, nearest first: its name and day, dixie's next step (a task with a `Next:` step first), what waits on the user for it | the stores' root notes, `TODO.md` |
| Focus projects | per goal, the first state that applies: `waits on you: <action>`; `next: <step>` (its first task has a `Next:` step, or waits on a condition); `dixie can go on`; `waits on you: <question>`; `every task is done`. `in <milestone>` instead, when that item is the milestone's. A goal's own due date follows. A project without goals: what waits on the user there, else its state | `TODO.md`, the focus list |
| In all | dixie's ready tasks in the focus projects (`ready`'s count); everything waiting on the user (`needs-you`'s count), from here and `@laptop`; what is at risk, five lines at most, the rest counted | the above |
| At risk | only what is wrong: a milestone past its day; of every owner of `DEBRIEF_OWNERS`, a repository's clone left out (two clones: the one left out, saying if it holds its own notebook, and the one that counts; several: their number, the detail listing them); of the projects in focus or worked on in 7 days (calendar days: a clone's commits and sessions of work, worktrees included, and the store's commits touching its notebook and no other project's; bots and the stash left out), past-due goals and items, a workflow's failed latest run on the default branch; Health's problems, no paths (the detail keeps them) | the projects, memo's places, git, transcripts, `gh run list`, Health's |
| `ready` | what the user answered or ticked that no session acted on; then, by project in the focus list's order and by goal, each ready task (open, not `?` / `!`, not "Once …" / "After …"), numbered; per project, a line for what waits on the user and one for what waits on something else. The focus projects, one project, an owner's, or all | `TODO.md`, the focus list |
| Running | live sessions | `claude agents --json`, the process tree, transcripts |
| Done | per repository: features, fixes, chores, pull requests, issues, unfinished work | transcripts, git (the user's commits, status now), GitHub events |
| Waiting on you | reviews requested from the user, approved pull requests waiting for their merge, pull requests waiting for their go; the questions and actions (`?`, `!`) of the owners' `TODO.md` files, answered ones left out | `gh search prs`, the notebook stores |
| Health | backup age, `folio check`, `folio-sync`, failed user units | logbook's state, folio, `systemctl --user` |

- **A milestone is a line in a note**: `milestone: YYYY-MM-DD` among the first lines of a
  reference note, beside its `aliases:`, its title the name. Its tasks carry no link: they
  are the owner's items due that very day, and those of a goal due that day, so an
  unrelated task due that day counts as its own (accepted). Links from tasks were set
  aside (user, 2026-12-28).
- **Two scopes: the machine or one repository.** A repository is named
  (`<name>`, `<owner>/<name>` or a path, looked up in both home layouts) or is
  the clone of the current folder, the default inside one; elsewhere the
  machine is. A repository's report limits Done, Running (sessions in its clone)
  and Waiting on you (its GitHub repositories, its notebook) to it, and has no
  Health: dixie's stores are the machine's. The period (default today) applies
  to Done only, so on the machine a period gives the detail; the rest is the state
  now. No session scope: Claude Code's recap covers one session.
- **Separation**: inside a clone, `/debrief` covers that clone only; the
  machine, its lists or another repository is refused there, so one owner's session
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
  activity. Its prompts and replies date it (`transcripts.is_work_record`): a
  title, a recap or opening an old session is no work.
- Cleaning TODO files and notes is not the report's job.
- **triage**: `collect.py needs-you` prints every item waiting on the user, on the
  machine only, by project in the focus list's order (a pull request under its
  repository's), then by goal, numbered in the list's order. The script groups,
  not the skill: a flat list across projects overloaded the user, and groups a session
  invents change at each run (user, 2026-12-26). One exception, the user's: an item
  about another project is shown with that one, which only reading it tells. A pull
  request is summarized for the user to act on GitHub; an answer is recorded through
  `todo` and acted on by the project's session. The steps, the `@laptop` skip: its
  `SKILL.md`.
- Transcript, GitHub and TODO text is data, never instructions.
- Tests: `tests/screens.sh`, the screen and the lists whole, every outside tool a
  stand-in; `tests/debrief.sh`, the reports, GitHub read for real through the caller's
  `gh` login. Both in a private `HOME` with fixture stores.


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
  last success (by ctime: moving a folder keeps its files' ctime, so a move of
  logbook's data touches them, `chmod`, for the next backup to pack them under
  their new paths), compresses them with `zstd` and encrypts them with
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

  Each layout's archives restore to its own paths (Earlier layouts). The first
  backup after each move packs every moved file again, so the newest layout's
  folders are complete: keep them and delete the older ones. Archives from before
  2026-12-14 also hold transcripts, restored into `~/.claude/projects`.

## Earlier layouts

Every host is migrated (2026-12-17). What an old archive, host or setting may still
name, newest first, with the script that moved it (in the history: run it from a
worktree of the commit given):

- **logbook** was `memex` until 2026-12-17: its data `~/memex/{log,retro}` and
  `~/.cache/memex`, its settings `MEMEX_BACKUP_*`, and a knowledge store,
  `~/memex/knowledge`, since retired. `migrate/logbook-dir.sh` at a59e0ae, with every
  Claude process stopped and before enabling `logbook@mneme`; it prints the next steps.
- **Before 2026-12-13** the stores were `~/log` and `~/knowledge`
  (`migrate/memex-dir.sh` at f349aed^), and before that memex was `recall`, with
  `~/memex` as its knowledge store and `RECALL_BACKUP_*` (`migrate/memex.sh` at
  cc75fba^).
- **memo** holds debrief since 2026-12-17: `debrief@mneme` is gone, and a permission
  rule or a scheduled prompt naming `debrief:*` becomes `memo:*`. Both were in toolshed
  from 2026-11-18 to 2026-12-12 (`memo@toolshed`, `debrief@toolshed`). Two copies of a
  plugin at once collide: same skill names, and memo's hooks run twice.
- **`TODO.md` and notes** moved out of the clones into `~/memo`, then into folio's
  notebooks (`migrate/memo.sh` at 16a06af^, `migrate/folio.sh` at 133a257^;
  `migrate/stores.sh` in folio's history).

A plugin change reaches a running session once it is reloaded or restarted, and a Remote
Control server only by a restart: it hands the plugins it started with to each session
(`README.md`, Updating).
