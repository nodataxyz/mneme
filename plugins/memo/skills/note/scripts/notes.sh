#!/usr/bin/env bash
# Set up or list the current folder's fleeting notes: the markdown files of its
# folio notebook, except TODO.md, its item details under todo/ and index.md (the
# notebook's entry).
#
# Usage: notes.sh init [--local]   create the notebook if needed (folio init,
#                                  in the owner's store, or with --local a notes/
#                                  folder in the folder); prints it
#        notes.sh list   one line per note: file, created, age in days, state
#        notes.sh links <store>/<note>.md
#                        check a reference note's links: each resolves to one note
#                        of its store (wkref check fails at a store's root, where
#                        every notebook has a TODO.md)
#
# A note is stale once older than STALE_DAYS; its created date comes from the
# frontmatter, else the file's mtime. Exit codes: 0 ok, 1 broken or ambiguous links,
# 2 no notebook here, folio or wkref missing or failing, or not a store's note,
# 64 usage.
set -euo pipefail

readonly STALE_DAYS=28
readonly SECONDS_PER_DAY=86400
# Creates the current folder's notebook if needed ($1 = --local: as notes/).
init_notes() {
  if [[ ${1:-} == --local ]]; then
    folio init --local || exit 2
  else
    folio init || exit 2
  fi
}

# Prints the created date (YYYY-MM-DD) of a note.
created_date() {
  local created
  created=$(awk 'NR == 1 && $0 != "---" { exit }
    NR > 1 && $0 == "---" { exit }
    /^created: / { print $2; exit }' "$1")
  [[ -n $created ]] || created=$(date -r "$1" +%F)
  echo "$created"
}

# Prints one tab-separated line per note of the current notebook, oldest first.
list_notes() {
  local notebook note created age now
  notebook=$(folio --dir) || exit 2
  now=$(date +%s)
  find "$notebook" -mindepth 1 -name '.*' -prune -o -name '_*' -prune -o -path "$notebook/todo" -prune \
    -o -type f -name '*.md' ! -path "$notebook/TODO.md" ! -path "$notebook/index.md" -print | while IFS= read -r note; do
    created=$(created_date "$note")
    age=$(((now - $(date -d "$created" +%s)) / SECONDS_PER_DAY))
    printf '%s\t%s\t%s\t%s\n' "$note" "$created" "$age" \
      "$( ((age > STALE_DAYS)) && echo stale || echo fresh)"
  done | sort -t $'\t' -k2,2
}

# Prints each link of reference note $1 that resolves to no note, or to several; fails
# if any does.
check_reference_links() {
  local note store links bad
  command -v wkref >/dev/null || { echo "wkref is not installed (see mneme's README)" >&2; exit 2; }
  note=$(readlink -m "$1")
  store=$(dirname "$note")
  [[ -f $note && -e $store/.folio ]] || { echo "$1: not a note at a store's root" >&2; exit 2; }
  links=$(wkref links "$note" --root "$store") || exit 2  # wkref said why
  # A target "(broken)", or several notes: "-> a/x.md, b/x.md".
  bad=$(grep -E -- '-> (\(broken\)$|.*\.md, .*\.md$)' <<<"$links" || true)
  [[ -z $bad ]] || { echo "$bad"; exit 1; }
  echo "$1: links ok"
}

# Exits 2 when folio is missing.
require_folio() {
  command -v folio >/dev/null || { echo "folio is not installed (see mneme's README)" >&2; exit 2; }
}

main() {
  case "$#:$*" in
    "1:init" | "2:init --local") require_folio; init_notes "${2:-}" ;;
    "1:list") require_folio; list_notes ;;
    "2:links "*) check_reference_links "$2" ;;
    *)
      echo "usage: notes.sh init [--local] | list | links <store>/<note>.md" >&2
      exit 64
      ;;
  esac
}

main "$@"
