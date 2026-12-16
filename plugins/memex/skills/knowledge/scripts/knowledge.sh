#!/usr/bin/env bash
# The knowledge store at ~/memex/knowledge: layers global/ and one folder per owner.
#
# Usage: knowledge.sh scope [dir]          print the scope of dir: its owner, or global
#        knowledge.sh init [owner]         create the store, or one owner's layer
#        knowledge.sh find <regex> [owner] matching entries in global and one owner
#        knowledge.sh check                links, upward-only rule, dead paths, orphans
#        knowledge.sh gate                 links and upward-only rule only (writer's gate)
#        knowledge.sh dream [owner]        dream proposals of the scope (dream.sh list)
#        knowledge.sh apply <id>... [why]  approve proposals: applied in the background
#        knowledge.sh reject <id>... [why] decline proposals; the reason tunes later dreams
#        knowledge.sh retire <entry>...    retire entries the user names (no proposal needed)
#
# Scope: a directory under ~/<Host>/<owner>/<repo> or ~/src/<Host>/<owner>/<repo>
# belongs to <owner> (the two layouts of clones); anything else (home, scratch,
# tmp) is global. find searches the scope of
# the current directory unless an owner is given.
# Exit codes: 0 ok, 1 check failed, 2 no store yet, 64 usage.
set -euo pipefail

SKILL_DIR=$(dirname "$(dirname "$(readlink -f "$0")")")
readonly SKILL_DIR
# shellcheck source=../../log/scripts/common.sh
source "$SKILL_DIR/../log/scripts/common.sh"
readonly GLOBAL_LAYER=global
readonly MAX_LINES_PER_ENTRY=5

# Prints the owner of a directory under ~/<Host>/<owner>/<repo> or
# ~/src/<Host>/<owner>/<repo> (a Host neither hidden, scratch nor tmp), else "global". Clones are looked for in both
# layouts, so a path written in one still scopes after the move to the other.
scope_of() {
  local host owner rest root
  IFS=/ read -r host owner rest <<<"$(home_key "$(realpath -m "$1")")"
  if [[ -n $host && -n $owner && $host != .* && $host != scratch && $host != tmp ]]; then
    for root in "${CLONE_ROOTS[@]}"; do
      if compgen -G "$root/$host/$owner/*/.git" >/dev/null; then
        echo "$owner"
        return
      fi
    done
  fi
  echo "$GLOBAL_LAYER"
}

require_store() {
  [[ -d $KNOWLEDGE_DIR/$GLOBAL_LAYER ]] || {
    echo "knowledge: no store at $KNOWLEDGE_DIR yet (nothing remembered so far)" >&2
    exit 2
  }
}

# Writes a layer's #moc index (the layer's folder exists); an owner's index links
# up to the global one.
write_index() {
  local layer="$1"
  {
    printf -- '---\ncreated: %s\n---\n# %s\n\n#moc\n\n' "$(date +%F)" "$layer"
    if [[ $layer == "$GLOBAL_LAYER" ]]; then
      echo "Facts about no single owner: the agent, its hosts, devices, tools."
    else
      echo "Facts about $layer's projects. Up: [[$GLOBAL_LAYER]]"
    fi
    printf '\n## Entries\n'
  } >"$KNOWLEDGE_DIR/$layer/$layer.md"
}

# Creates the store (git repo, rules, global layer) and optionally an owner layer.
# Commits only the scaffold files it created: an existing file may hold hand edits.
init_store() {
  local owner="${1:-}" created=() layer
  if [[ ! -d $KNOWLEDGE_DIR/.git ]]; then
    mkdir -p "$KNOWLEDGE_DIR"
    git -C "$KNOWLEDGE_DIR" init -q
  fi
  if [[ ! -f $KNOWLEDGE_DIR/.wikijump ]]; then
    touch "$KNOWLEDGE_DIR/.wikijump"
    created+=(.wikijump)
  fi
  if [[ ! -f $KNOWLEDGE_DIR/CLAUDE.md ]]; then
    cp "$SKILL_DIR/store/CLAUDE.md" "$KNOWLEDGE_DIR/CLAUDE.md"
    created+=(CLAUDE.md)
  fi
  if [[ ! -f $KNOWLEDGE_DIR/.gitignore ]]; then
    printf '.lock\n' >"$KNOWLEDGE_DIR/.gitignore"
    created+=(.gitignore)
  fi
  local layers=("$GLOBAL_LAYER")
  [[ -n $owner && $owner != "$GLOBAL_LAYER" ]] && layers+=("$owner")
  for layer in "${layers[@]}"; do
    [[ -f $KNOWLEDGE_DIR/$layer/$layer.md ]] && continue
    mkdir -p "$KNOWLEDGE_DIR/$layer"
    write_index "$layer"
    created+=("$layer/$layer.md")
  done
  if ((${#created[@]})); then
    git -C "$KNOWLEDGE_DIR" add -- "${created[@]}"
    git -C "$KNOWLEDGE_DIR" commit -q -m "Set up knowledge layers: ${owner:-$GLOBAL_LAYER}" \
      -- "${created[@]}"
  fi
  echo "$KNOWLEDGE_DIR"
}

# Prints each matching entry of the global layer and one owner's, with a few lines.
find_entries() {
  local pattern="$1" owner="${2:-$(scope_of "$PWD")}"
  require_store
  local layers=("$KNOWLEDGE_DIR/$GLOBAL_LAYER")
  [[ $owner != "$GLOBAL_LAYER" && -d $KNOWLEDGE_DIR/$owner ]] && layers+=("$KNOWLEDGE_DIR/$owner")
  if [[ $owner == "$GLOBAL_LAYER" ]]; then
    echo "# scope: $GLOBAL_LAYER"
  else
    echo "# scope: $owner + $GLOBAL_LAYER"
  fi
  local entry
  while IFS= read -r entry; do
    echo "## ${entry#"$KNOWLEDGE_DIR"/}"
    rg -i -m "$MAX_LINES_PER_ENTRY" --no-filename -- "$pattern" "$entry" || true
  done < <(rg -i -l --glob '*.md' -- "$pattern" "${layers[@]}" | sort)
}

# Prints the path of every entry, NUL-terminated: markdown files in the layers.
store_entries() {
  find "$KNOWLEDGE_DIR" -mindepth 2 -name '*.md' -not -path '*/.*' -print0
}

# Prints "<basename> <layer>" for every entry.
entry_layers() {
  local entry name
  while IFS= read -r -d '' entry; do
    entry=${entry#"$KNOWLEDGE_DIR"/}
    name=${entry##*/}
    echo "${name%.md} ${entry%%/*}"
  done < <(store_entries)
}

# Reports links that point down (global → owner) or across (owner → other owner).
check_upward_links() {
  local -A layer_of
  local name layer
  while read -r name layer; do layer_of[$name]=$layer; done < <(entry_layers)
  local violations=0 entry source target target_layer
  while IFS= read -r -d '' entry; do
    source=${entry#"$KNOWLEDGE_DIR"/}
    source=${source%%/*}
    while IFS= read -r target; do
      target_layer=${layer_of[$target]:-}
      [[ -z $target_layer || $target_layer == "$source" || $target_layer == "$GLOBAL_LAYER" ]] && continue
      echo "link not upward: ${entry#"$KNOWLEDGE_DIR"/} → [[$target]] ($target_layer)"
      violations=$((violations + 1))
    done < <(grep -o '\[\[[^]]*\]\]' "$entry" | sed -E 's/^\[\[([^]|#]*).*/\1/' | sort -u)
  done < <(store_entries)
  ((violations == 0))
}

# Reports paths under "## Paths" that no longer exist on this host.
check_paths() {
  local this_host dead=0 entry path listed
  this_host=$(hostname)
  while IFS= read -r -d '' entry; do
    while IFS= read -r listed; do
      path=$listed
      if [[ $listed =~ ^([A-Za-z0-9.-]+):([/~].*)$ ]]; then
        [[ ${BASH_REMATCH[1]} == "$this_host" ]] || continue
        path=${BASH_REMATCH[2]}
      fi
      path=${path/#\~/$HOME}
      if [[ ! -e $path ]]; then
        echo "dead path: ${entry#"$KNOWLEDGE_DIR"/}: $listed"
        dead=$((dead + 1))
      fi
    done < <(awk '/^## /{in_paths = ($0 == "## Paths"); next}
      in_paths && match($0, /^- `[^`]+`/) {print substr($0, RSTART + 3, RLENGTH - 4)}' "$entry")
  done < <(store_entries)
  ((dead == 0))
}

# Reports owner-layer entries not named <owner>.md or <owner>-<slug>.md: the
# prefix keeps basenames unique across layers without revealing other layers.
check_names() {
  local violations=0 entry layer name
  while IFS= read -r -d '' entry; do
    entry=${entry#"$KNOWLEDGE_DIR"/}
    layer=${entry%%/*}
    name=${entry##*/}
    name=${name%.md}
    [[ $layer == "$GLOBAL_LAYER" || $name == "$layer" || $name == "$layer"-* ]] && continue
    echo "name without owner prefix: $entry"
    violations=$((violations + 1))
  done < <(store_entries)
  ((violations == 0))
}

# The writer's gate: names, links resolve and point upward. Dead paths do not block it.
gate_store() {
  require_store
  check_names && wkref check --root "$KNOWLEDGE_DIR" && check_upward_links
}

check_store() {
  require_store
  local failed=0
  echo "## wkref check"
  wkref check --root "$KNOWLEDGE_DIR" || failed=1
  echo "## names"
  check_names || failed=1
  echo "## upward links"
  check_upward_links || failed=1
  echo "## paths"
  check_paths || failed=1
  echo "## orphans (information only)"
  wkref orphans --root "$KNOWLEDGE_DIR" || true
  ((failed == 0)) && echo "knowledge: ok"
  return "$failed"
}

main() {
  local command="${1:-}"
  case $command in
    scope) scope_of "${2:-$PWD}" ;;
    init) init_store "${2:-}" ;;
    find)
      [[ -n ${2:-} ]] || { echo "usage: knowledge.sh find <regex> [owner]" >&2; exit 64; }
      find_entries "$2" "${3:-}"
      ;;
    check) check_store ;;
    gate) gate_store ;;
    dream) "$SKILL_DIR/scripts/dream.sh" list "${2:-}" ;;
    apply) shift; "$SKILL_DIR/scripts/dream.sh" approve "$@" ;;
    reject) shift; "$SKILL_DIR/scripts/dream.sh" reject "$@" ;;
    retire) shift; "$SKILL_DIR/scripts/dream.sh" retire "$@" ;;
    *)
      echo "usage: knowledge.sh scope|init|find|check|gate|dream|apply|reject|retire" >&2
      exit 64
      ;;
  esac
}

main "$@"
