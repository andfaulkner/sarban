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
| `./cb graft stats` | Graft's own readout for the latest session: graft-vs-source read mix and tokens saved. |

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

Run `./cb graft savings` for the per-session table, or `./cb graft savings --trend` for the daily trend:

```
Date         Sessions    w/Graft         Billed      Saved      %  gReads  sReads  gTurns
────────────────────────────────────────────────────────────────────────────────────────────
2026-09-15          2  1/2 (50%)     48,054,507          0   0.0%       1      23       1
2026-09-16         37  0/37 (0%)    186,708,766          0   0.0%       0     148       0
...
```

`--weekly` groups by ISO week instead of day. The trend shows the real adoption story: what fraction of sessions use graft at all, and how that changes over time.

- **Billed** - input tokens the session consumed.
- **Saved** - tokens graft saved by answering from the graph instead of file reads.
- **%** - `saved / (billed + saved)` - the fraction of tokens that weren't needed.
- **gReads / sReads** - graft retrievals vs raw source-file reads.

Which commands feed the numbers:

- `./cb graft grep` and `./cb graft callers` (and the MCP `graft_find_all` / `graft_trace_calls`) print a `[graft] tokens saved` header on every hit.
- `./cb graft ask` prints one too, but only because of the local patch in `patches/` - upstream graft drops the baseline when it fuses results across repos. The MCP `graft_find_code` result is formatted upstream without the header, so MCP asks never contribute to savings.
- `skeleton` and `map` usually print nothing. Their output is small, so there is little to claim.

The header is also what tells Claude to close a reply with the tally line. No header, no tally.

Session data lives in `graft/children/_workspace/.cache/session/`, one JSON file per Claude Code session. `./cb graft stats` reads the most recent one. `./cb graft savings` reads them all. If a stock graft process ran at the workspace root, its sessions land in `graft/.cache/session/` instead. `./cb graft build` folds those into the workspace directory before removing the root cache, and `savings` reads both while they coexist.

## Keeping the wiring intact

Graft maintains its own wiring. Every session start and every MCP server boot runs a reconcile step. If it finds a shim at `.claude/helpers/graft-hooks.cjs`, or a settings entry naming one, or a version stamp for the repo, it re-runs its init: it rewrites the shims with an absolute `BAKED` path to one machine's nvm install, re-merges its hook blocks into `.claude/settings.json`, and resets the `.mcp.json` graft entry to `"command": "graft"`.

This workspace keeps its graft wiring where graft does not look:

- `scripts/graft/claude-hook.sh` sets the federation environment and execs the entry. Every graft hook in `settings.json` and the graft statusline line go through it.
- `scripts/graft/graft-entry.cjs` loads `hooks.js` or `statusline.js` from the installed package. It has no machine-specific path, so it never needs regenerating.
- Nothing lives at `.claude/helpers/graft-hooks.cjs` or `graft-statusline.cjs`, and no settings entry names them.

With nothing to recognise, graft treats the workspace as unwired and leaves it alone. `tests/graft-wiring/unit.test.ts` pins this: no shims in `.claude/helpers`, every hook routed through the wrapper, graft pinned to the exact version the patch was made for, the patch applied, and `.mcp.json.example` in workspace-mode shape.

Graft can also wire the **user level**. `graft init` without `--no-global` writes a stock shim to `~/.claude/helpers/graft-hooks.cjs`, five hook blocks into `~/.claude/settings.json` that point at it, and a stock `mcpServers.graft` entry into `~/.claude.json`. All three run in every Claude session on the machine, at each project's root, with no federation environment. In this workspace that means a second graph of ai-workspace itself under `graft/`, session files under `graft/.cache/session/`, a stock MCP server per session, and the reconcile that rewrites repo files. The session-start hook warns when either user-level piece is present. To remove them:

```
jq '.hooks |= with_entries(.value |= map(select(((.hooks // []) | any(.command // "" | tostring | contains("graft-hooks.cjs"))) | not)))' \
  ~/.claude/settings.json > /tmp/settings.json && mv /tmp/settings.json ~/.claude/settings.json
jq 'del(.mcpServers.graft)' ~/.claude.json > /tmp/claude.json && mv /tmp/claude.json ~/.claude.json
rm ~/.claude/helpers/graft-hooks.cjs
```

Then restart Claude Code. If you ever run `graft init` again, pass `--no-global`.

If someone runs `graft init` at the root anyway, graft adds its stock files and blocks next to ours. Symptoms: two shim files appear under `.claude/helpers`, `settings.json` gains hook entries naming `graft-hooks.cjs`, and the session-start hook prints a `stock wiring found` warning. Recovery: delete the two shim files, remove the added blocks from `settings.json`, run `./cb setup` to repair `.mcp.json`, and delete `graft/.cache/wiring-stamp.json`. The test suite fails until that is done.

## MCP tools

When the graft MCP server is connected, the same queries are available as tools. The MCP server keeps the parsed graph in memory so repeated calls are sub-second.

The `.mcp.json` graft entry must match `.mcp.json.example`: the `npx`-wrapped `mcp repos` command with `GRAFT_CONTEXT_MAP` and the two no-ignore flags set to absolute paths. `./cb setup` writes and repairs it. A stock `"command": "graft"` entry serves the workspace's own graph instead of the selected repos.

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
