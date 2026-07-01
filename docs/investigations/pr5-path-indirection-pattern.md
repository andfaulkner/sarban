# PR #5: The Path Indirection Pattern

**PR:** [feat(setup): discover repos from arbitrary paths via REPO_SOURCES](https://github.com/cloudbeds/ai-workspace/pull/5)
**Author:** Steven Pribilinskiy
**Branch:** `feat/discover-repos-from-cache`

## What this PR actually does

Every utility in ai-workspace hardcoded `$WORKSPACE/repos/<name>` as the path to a repo. Steven introduced a **path indirection layer** so that a repo's basename (its identity in the workspace) is decoupled from its filesystem location.

The entire PR is one idea applied everywhere: **stop concatenating paths, start looking them up.**

## The pattern in three parts

### 1. A single source of truth for "name → path"

`setup.sh` now populates a `DIR_PATH` associative array during discovery. Every repo, regardless of where it lives on disk, gets an entry:

```
DIR_PATH["mfd-common"] = "/Users/stevenp/projects/cloudbeds/microfrontends/mfd-common"
DIR_PATH["mfd"]        = "/Users/andrew/projects/cloudbeds/repos/mfd"
```

This array is serialized to `.claude/selected-repo-paths.txt` as a TSV file (`basename<TAB>absolute_path`) so scripts that run outside of setup.sh can rebuild the same lookup.

### 2. Every path reference goes through the lookup

The mechanical change across every utility is the same substitution:

| Before | After |
|--------|-------|
| `$WORKSPACE/repos/$repo` | `${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}` |
| `$REPOS_DIR/$repo` | `$(repo_path "$repo")` |

The fallback (`:-$WORKSPACE/repos/$repo`) is intentional — it preserves backward compatibility for the default flow where repos live under `repos/`.

In `cb-git`, this becomes a `repo_path()` function that reads from the paths file:

```bash
repo_path() {
  _load_repo_path_cache
  echo "${REPO_PATH_CACHE[$1]:-$REPOS_DIR/$1}"
}
```

In standalone scripts (`generate-missing-claude-md.sh`, `generate-repo-oneliners.sh`), each script bootstraps its own `DIR_PATH` array from `selected-repo-paths.txt` when running outside of `setup.sh`.

### 3. Discovery is pluggable

`discover_repos()` becomes a dispatcher that iterates over `REPO_SOURCES` (CSV, default `repos`). Each source has its own `discover_from_*` function, but they all feed into the same `_record_repo()` inner loop that populates the shared `DIR_PATH` array.

The recording logic (git validation, remote parsing, collision detection, GitHub org membership check) was **extracted from the original `discover_repos`** into `_record_repo()` so that every source gets the same treatment without duplicating it.

## How to replicate this for a new utility

If you're writing a new script or modifying an existing one that references repo paths, apply this checklist:

### If the script runs inside setup.sh (sourced or called from `main()`)

Use `DIR_PATH` directly:

```bash
local dir="${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}"
```

### If the script runs standalone (invoked from `cb` or directly)

Bootstrap `DIR_PATH` from the paths file at the top of the script, using the same stanza Steven added to the generator scripts:

```bash
declare -A DIR_PATH=()
paths_file="$WORKSPACE/.claude/selected-repo-paths.txt"
if [[ -f "$paths_file" ]]; then
  while IFS=$'\t' read -r repo_name repo_abs_path; do
    [[ -z "$repo_name" || -z "$repo_abs_path" ]] && continue
    DIR_PATH["$repo_name"]="$repo_abs_path"
  done < "$paths_file"
fi
unset paths_file repo_name repo_abs_path
```

Then replace every `$WORKSPACE/repos/$repo` or `$REPOS_DIR/$repo` with `${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}`.

### If the script is cb-git (or another script that uses the `repo_path()` function)

Just call `repo_path "$repo"` — the cache/fallback is handled for you.

### If the script passes paths to Claude prompts

Steven also updated the Claude prompts in `generate-missing-claude-md.sh` and `generate-repo-oneliners.sh` to embed the actual absolute path instead of `repos/<name>/`. This matters because Claude needs to `Read` files at real paths:

```bash
# Before
"Read these files in repos/${repo}/"

# After
local dir="${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}"
"Read these files in ${dir}/"
```

## Files that need this treatment but don't have it yet

Any script or utility that constructs a repo path by concatenation is a candidate. To find them:

```bash
grep -rn 'repos/\$' scripts/ --include='*.sh'
grep -rn 'REPOS_DIR/\$' scripts/ --include='*.sh'
```

## The supporting infrastructure

| File | Role |
|------|------|
| `scripts/setup/_repo-utils.sh` | Shared helpers: `is_git_repo`, `display_path`, `parse_external_row`, `derive_worktree_id` |
| `.claude/selected-repo-paths.txt` | Generated TSV: `basename<TAB>absolute_path` — the serialized form of `DIR_PATH` |
| `.claude/settings.local.json` | `permissions.additionalDirectories` updated with external paths so Claude Code can access them |
| `.env` | `REPO_SOURCES`, `REPO_EXTERNAL_FILE`, `REPO_EXTERNAL_INCLUDE`, `REPO_EXTERNAL_EXCLUDE`, `REPO_EXTERNAL_TYPES` |

## Key design decisions

1. **No default for `REPO_EXTERNAL_FILE`** — forces explicit opt-in. No magic path discovery.
2. **First-source-wins on collisions** — when the same basename appears in `repos/` and the external index, the source listed first in `REPO_SOURCES` wins. Simple, predictable.
3. **Fallback preserves backward compatibility** — every `${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}` means the default flow (no `REPO_SOURCES` set) works identically to before.
4. **Worktree identity uses parent prefix** — `mfd-common.worktrees/feat-x` becomes `mfd-common-wt-feat-x`, preventing cross-repo branch name collisions.
5. **`=()` initialization** — all associative arrays are initialized empty so `${#NAME[@]}` is safe under `set -u` before any writes.
