# Graft Code Graph

Graft builds a lightweight code graph over the selected repos. Each symbol gets a short markdown node with its `file:line` span and a wiring graph of who-calls-what, so a single query replaces reading whole files. The graph refreshes itself before every query, including uncommitted edits.

## How it runs in this workspace

Graft runs in workspace mode rooted at `repos/`. Each selected repo is its own child graph stored at `graft/children/<name>/`, never inside the repo itself. `repos/` stays gitignored and untouched.

Output paths are relative to `repos/`, so prefix `repos/` when opening a file from the workspace root. Add `--in <name>/` to scope a query to one repo.

Only directories listed in `scripts/graft/only-dirs.conf` are indexed per repo. Run `./cb graft dirs` to see the current list. Anything outside those directories needs plain `grep -rn`.

## Commands

All commands go through `./cb graft`. Never run bare `graft` or `npx graft` - a guardrail blocks it because unguarded discovery would index every clone under `repos/`, not just the selection.

| Command | What it does |
|---|---|
| `./cb graft ask "<question>" --source` | Ranked search. Returns the top hits with code inlined. The default for "how does X work" or "where is Y". |
| `./cb graft grep "<pattern>"` | Every occurrence, grouped by enclosing symbol. Use when you need them all. |
| `./cb graft skeleton <file>` | A file's full API in ~200 tokens - every signature and span. |
| `./cb graft callers <symbol>` | Who calls this symbol. Add `--direction out` for what it calls, `--depth all` for the full blast radius. |
| `./cb graft map` | Orientation for an unfamiliar repo - directory clusters, hubs, hotspots. |
| `./cb graft build` | Force a full rebuild. Normally not needed since queries auto-refresh. |
| `./cb graft status` | Compare the built index against the current selection. |
| `./cb graft dirs` | Print each repo's indexed directories. |
| `./cb graft savings` | Token savings report across sessions. |

## Cross-repo queries

Bridge nodes at `graft/children/<name>/xrepo-*.md` connect repos. They cover federation module providers, `@cloudbeds/*` package consumers, and the repo roster.

- Federation consumers: `./cb graft grep "mfdCommon/Hooks"` finds every repo that imports that module.
- Package consumers: `./cb graft ask "who consumes @cloudbeds/ui-library" --in mfd-common/`.
- PHP routes and API URL constants are not in the graph. Use `docs/reference/api-route-map.md` and `.claude/integration-map/` instead.

## Background upkeep

The graph stays fresh automatically:

- **Session start** - a hook rebuilds any stale children.
- **Branch changes** - `./cb checkout`, `pull`, `ticket`, and `worktree` trigger detached rebuilds.
- **Post-edit** - editing a federation config or `package.json` flags bridge nodes for regeneration, picked up at the next stop event.

`./cb graft build` is for forcing a rebuild by hand, or after selecting new repos with `./cb setup`.

## Token savings tracking

Graft tracks how many tokens each query saves compared to reading the same files directly. The `tool-savings` PostToolUse hook records savings per session alongside the total tokens billed for that session.

Run `./cb graft savings` to see the report:

```
Session            Billed      Saved        %   gReads     sReads
──────────────────────────────────────────────────────────────────
b600816c-6f4.. 33,065,795    120,400     0.4%       12         23
df06db15-568.. 14,545,211     84,200     0.6%        8          6
──────────────────────────────────────────────────────────────────
TOTAL (2)      47,611,006    204,600     0.4%       20         29
```

- **Billed** - input tokens the session consumed.
- **Saved** - tokens graft saved by answering from the graph instead of file reads.
- **%** - `saved / (billed + saved)` - the fraction of tokens that weren't needed.
- **gReads / sReads** - graft retrievals vs raw source-file reads.

Session data lives in `graft/children/_workspace/.cache/session/` (federation path) and `graft/.cache/session/` (legacy path). The command deduplicates and reads both.

## MCP tools

When the graft MCP server is connected, the same queries are available as tools. The MCP server keeps the parsed graph in memory so repeated calls are sub-second.

| MCP tool | CLI equivalent |
|---|---|
| `graft_find_code` | `./cb graft ask --source` |
| `graft_find_all` | `./cb graft grep` |
| `graft_trace_calls` | `./cb graft callers` |
| `graft_file_api` | `./cb graft skeleton` |
| `graft_repo_map` | `./cb graft map` |

## What's not indexed

- Repos outside `repos/` (the `REPO_SOURCES=external` case).
- Directories not in `scripts/graft/only-dirs.conf` for a given repo.
- Files added since the last query in a repo graft hasn't visited yet this session.

Run `./cb graft dirs` for the exact current list.
