---
name: note
description: Fleeting notes for the current project - decisions, research, design, work in progress - kept in the folder's folio notebook, outside the repo, until converted into the project's docs; and lasting reference notes (a client, a research project, a tool) at the root of the owner's notebook store. Use when a decision is made, when a plan or finding outlives its task, when a note is contradicted, or when the user asks for a note; convert, delete and create a reference note only on the user's word. Argument - `<title>[: what to capture]`, `reference <name>[: what]`, `list`, `check`, `convert <note>` or `delete <note>`.
argument-hint: "<title>[: what] | reference <name>[: what] | list | check | convert <note> | delete <note>"
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/notes.sh *), Bash(wkref *), Bash(folio --dir), Read(~/*/*/notebooks/**), Edit(~/*/*/notebooks/**), Write(~/*/*/notebooks/**), Read(~/**/notes/**), Edit(~/**/notes/**), Write(~/**/notes/**)
---

# Note

Request: $ARGUMENTS

**When a session writes one**, without being asked: when a decision is made, when a
plan or finding outlives its task, or when a note is contradicted. Update an existing
note before creating one; say what you wrote. Such a plan or finding does not stay in
`todo/`: `/todo` deletes that file with its task.

A note is fleeting: it exists to be turned into the project's docs, which do not
exist yet and are written from the notes later. Notes live in the current folder's
folio notebook, printed by `folio --dir` (for a repository, the notebook named after
it in its owner's store; a `notes/` folder inside any other folder), beside its
`TODO.md` and the item details under `todo/`, never in a project repo. A store is
versioned and synced by folio's `folio-sync` service; a local `notes/` is neither.
With no notebook yet, `notes.sh init` creates it in the owner's store; when no store
serves the folder it fails and folio says so: ask the user whether to set up the store
first or use a local `notes/` (`notes.sh init --local`), as `/todo init` does.

**Reference notes** are the exception: the owner's knowledge base, for the user and
the agents (what the team must read stays in its own tools, linked from the note). One
note per thing that has no folder (a client, a research project, a tool, a method), flat
at the root of the owner's store (`<store>/<name>.md`). The store:
the folder above `folio --dir`'s notebook, marked by `.folio`; never create a notebook to
find it. Outside a notebook, or in a local `notes/` (no store), ask the user which
owner's store (`~/notes/<owner>/notebooks`, or `~/<Host>/<owner>/notebooks`). It says what the thing is, what is known, with dates and sources, and links to
its tools, documents and related notes. It is lasting, never stale, deleted only with
the user.

- Its kind as tags on the line after the title, from: `#client`, `#research`,
  `#tool`, `#method`. Tags say what a note is, never its state or dates (a project's
  are in its notebook's `TODO.md`).
- People by first name and role; no contact details of people outside the owner's
  organisation (they stay in email and documents).

Notes hold only what is private and what nothing else can tell: decisions and their
why, outside facts, intent. What may be public goes to the project's docs (`README.md`,
`ARCHITECTURE.md`), never into a note. Notes are context, not truth: a fact is checked
against the code or the system before acting on it, and a note it contradicts is
corrected.

**Reaching a note.** No note is loaded at session start: a session is told its own
project's notebook and where to start in it, and memo's name trigger points Claude to
another notebook or a reference note when the user's message names it (its folder
or file name, or an alias). So:
- A project notebook's entry is its `index.md`: one line per note, `- [[<slug>]]: when
  it matters`, `TODO.md` first, when there is one (`- [[TODO]]: its tasks.`). Every note of
  the notebook is listed there; a note no other note links to is an orphan.
- Optional aliases, other names the user may use: an `aliases: <a>, <b>` line among
  the first lines of a reference note or of a notebook's `index.md`
  (`aliases: VPN, tailscale`).
- A milestone (only when the user sets one): a `milestone: YYYY-MM-DD` line there too, in
  a reference note. `/debrief` shows it by the note's title; its tasks are those due that
  very day, or whose goal is, in the owner's projects; delete the line once it is over.

## Format

Filename: lowercase kebab-case slug of the title (`auth-flow.md`), unique in the notebook.

```markdown
---
created: YYYY-MM-DD
---
# Title

#tag

What is being worked out: facts, options, reasoning, open points.
Related: [[other-note]]
```

- `created` is the only frontmatter field (`date +%F`). Tags and links go in the
  body: `wkref` skips frontmatter.
- Link only notes that exist; never invent a target.

## Operations

- **Write** (`<title>[: what to capture]`):
  1. `${CLAUDE_SKILL_DIR}/scripts/notes.sh init`. It prints the notebook folder, creating the notebook when the folder has none.
  2. A note on the subject exists (that slug, or a line of `index.md`): update it
     with the new content, keep `created`. Otherwise create it from the format above.
  3. Content: what the user asked to capture, or the decision, plan or finding that
     called for the note, from the request and the session.
     Dense and factual; no filler, no next steps beyond the note's open points.
  4. List it in the notebook's `index.md` (create it if missing: `# Index`, then the
     `TODO.md` line of **Reaching a note**), one line saying when it matters; link
     related notes; run `wkref check --root <notebook>` and fix what you
     introduced. Report the note's path.
- **Reference note** (`reference <name>[: what to capture]`): `<store>/<name>.md`,
  `<name>` in lowercase kebab-case, its kind tags
  under the title; content as Write's steps 2-3. Check its links with
  `${CLAUDE_SKILL_DIR}/scripts/notes.sh links <store>/<name>.md` and fix what it
  reports. Report its path.
  `reference list`: the store's root `*.md`, with their kind tags.
  Deleting one: as delete, with `--root <store>`.
- **list**: `${CLAUDE_SKILL_DIR}/scripts/notes.sh list` prints file, created, age in
  days and `stale` (older than 28 days) or `fresh`. Show it as a short table.
- **check**: `wkref check --root <notebook>` (must pass), `wkref orphans --root
  <notebook>` (a note missing from `index.md`: list it there, move it to the
  project's docs if it may be public, or delete it with the user), and the stale
  notes from `list`.
- **convert** `<note>`:
  1. Read it. Propose where each lasting part goes in the project's docs:
     `README.md` (overview, quick start), `ARCHITECTURE.md` (design), `CLAUDE.md`
     (what Claude needs every session), `docs/`. Show the edits; wait for approval.
  2. Apply them; committing follows the project's git workflow.
  3. Ask whether to delete the note. Delete only on an explicit yes (see delete).
- **delete** `<note>`: only after the user's explicit yes in this session: its
  line in `index.md` first, then `wkref rm <file> --root <notebook>`. It refuses
  when other notes link to the note: show `wkref backlinks` and ask how to proceed.

## Never

- Convert or delete a note, or create a reference note, unless the user asked in this
  session. A reference note found wrong is corrected.
- Commit a store, or write a note into a project repo.
- Rename or delete with plain `mv` / `rm`: use `wkref mv` / `wkref rm`.
