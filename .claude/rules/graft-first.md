# Graft First

For any lookup inside the selected repos, prefer the `graft_*` MCP tools over the CLI or a raw
grep/read — the MCP server keeps the graph parsed in memory, so repeated calls answer in well
under a second once warm. Fall back to the CLI (`./cb graft ask`/`grep`/`callers`/`skeleton`/`map`)
only when the MCP server isn't connected.

Pick the tool for the shape of the question:

- "How does X work" / "where does Y happen" → `graft_find_code` (CLI: `graft ask --source`).
- Need every occurrence, not a ranked top-N → `graft_find_all` (CLI: `graft grep`).
- Who calls a symbol, what it calls, or the blast radius before a rename or multi-file change →
  `graft_trace_calls` (CLI: `graft callers --depth all`).
- A file's whole API before reading it → `graft_file_api` (CLI: `graft skeleton`).
- Orientation in an unfamiliar area → `graft_repo_map` (CLI: `graft map`).

The graph runs in graft's workspace mode, rooted at `repos/`. Each selected repo is its own scope,
`<name>/` (not `repos/<name>/`) — output paths are relative to `repos/`, so prefix `repos/` when
opening a file from the workspace root. Child graphs live in `graft/children/`, never inside a
child repo, so `repos/` stays ignored by git. Run the CLI only as `./cb graft <args>` — bare
`graft`/`npx graft` is guardrail-blocked (unguarded discovery would index every clone, not just
the selection).

Add `--in <name>/` (CLI) or `in` (MCP) when the repo is known: it avoids re-ranking across every
selected repo on every call, and is the only reliable way to surface a cross-repo bridge node.

Cross-repo consumers of a federation module aren't edges in the graph — find them with
`./cb graft grep "<alias>/<Module>"` (for example `./cb graft grep "mfdCommon/Hooks"`). Providers,
`@cloudbeds/*` packages, and the repo roster live in generated `graft/children/<name>/xrepo-*.md`
nodes — ask `./cb graft ask "who consumes ..." --in <name>/` to find them.

The index does not cover everything. Reach for plain `grep -rn` instead for:

- Inside `mfd`, everything except `classes/`, `symfony-flex/src/`, and `migrations/`.
- Inside `bookingengine-front` and `gx-whistle-guest`, everything outside `src/`.
- Any repo not in `.claude/selected-repos.txt`, or living outside `repos/` (`REPO_SOURCES=external`).

Run `./cb graft dirs` for the exact, current list — the index reflects the last build, so treat an
answer as possibly one turn behind your own uncommitted changes.
