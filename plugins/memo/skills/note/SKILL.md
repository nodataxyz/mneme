---
name: note
description: Fleeting notes for the current project, written only on the user's request - research, design, work in progress - kept in the folder's folio notebook, outside the repo, until converted into the project's docs; and lasting reference notes (a client, a research project, a tool) at the root of the owner's notebook store. User-invoked only. Argument - `<title>[: what to capture]`, `reference <name>[: what]`, `list`, `check`, `convert <note>` or `delete <note>`.
argument-hint: "<title>[: what] | reference <name>[: what] | list | check | convert <note> | delete <note>"
disable-model-invocation: true
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/notes.sh *), Bash(wkref *), Bash(folio --dir), Read(~/*/*/notebooks/**), Edit(~/*/*/notebooks/**), Write(~/*/*/notebooks/**), Read(~/**/notes/**), Edit(~/**/notes/**), Write(~/**/notes/**)
---

# Note

Request: $ARGUMENTS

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
at the root of the owner's store beside `PROJECTS.md` (`<store>/<name>.md`). The store:
the folder above `folio --dir`'s notebook, marked by `.folio`; never create a notebook to
find it. Outside a notebook, or in a local `notes/` (no store), ask the user which
owner's store, `~/notes/<owner>/notebooks` (or `~/<Host>/<owner>/notebooks`). It says what the thing is, what is known, with dates and sources, and links to
its tools, documents and related notes. It is lasting, never stale, deleted only with
the user.

- Its kind as tags on the line after the title, from: `#project` (listed in
  `PROJECTS.md`: see `/todo`'s Projects), `#client`, `#research`, `#tool`, `#method`.
  Tags say what a note is, never its state, priority or dates (`PROJECTS.md` holds
  those).
- People by first name and role; no contact details of people outside the owner's
  organisation (they stay in email and documents).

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
  2. Note with that slug exists: update it with the new content, keep `created`.
     Otherwise create it from the format above.
  3. Content: what the user asked to capture, from the request and the session.
     Dense and factual; no filler, no next steps beyond the note's open points.
  4. Link related notes; run `wkref check --root <notebook>` and fix what you
     introduced. Report the note's path.
- **Reference note** (`reference <name>[: what to capture]`): `<store>/<name>.md`,
  `<name>` in lowercase kebab-case (as in `PROJECTS.md` for a project), its kind tags
  under the title; content as Write's steps 2-3. Check its links with `wkref links
  <store>/<name>.md --root <store>` (absolute paths): none `(broken)`, none with
  several targets (`wkref check` fails at a store's root: every notebook has a
  `TODO.md`). Report its path, and for a `#project` whether `PROJECTS.md` lists it.
  `reference list`: the store's root `*.md` but `PROJECTS.md`, with their kind tags.
  Deleting one: as delete, with `--root <store>`.
- **list**: `${CLAUDE_SKILL_DIR}/scripts/notes.sh list` prints file, created, age in
  days and `stale` (older than 28 days) or `fresh`. Show it as a short table.
- **check**: `wkref check --root <notebook>` (must pass), `wkref orphans --root
  <notebook>` (information only), and the stale notes from `list`.
- **convert** `<note>`:
  1. Read it. Propose where each lasting part goes in the project's docs:
     `README.md` (overview, quick start), `ARCHITECTURE.md` (design), `CLAUDE.md`
     (what Claude needs every session), `docs/`. Show the edits; wait for approval.
  2. Apply them; committing follows the project's git workflow.
  3. Ask whether to delete the note. Delete only on an explicit yes (see delete).
- **delete** `<note>`: only after the user's explicit yes in this session:
  `wkref rm <file> --root <notebook>`. It refuses when other notes link to the
  note: show `wkref backlinks` and ask how to proceed.

## Never

- Create, convert or delete a note unless the user asked in this session.
- Commit a store, or write a note into a project repo.
- Rename or delete with plain `mv` / `rm`: use `wkref mv` / `wkref rm`.
