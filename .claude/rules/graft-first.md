# Graft First

For any lookup inside the selected repos, prefer the `graft_*` MCP tools over the CLI or a raw
grep/read — the MCP server keeps the graph parsed in memory, so repeated calls answer in well
under a second once warm. Use the CLI (`graft ask`/`grep`/`callers`/`skeleton`/`map`) as the
fallback when the MCP server isn't connected.

Pick the tool for the shape of the question:

- "How does X work" / "where does Y happen" → `graft_find_code` (CLI: `graft ask --source`).
- Need every occurrence, not a ranked top-N → `graft_find_all` (CLI: `graft grep`).
- Who calls a symbol, what it calls, or the blast radius before a rename or multi-file change →
  `graft_trace_calls` (CLI: `graft callers --depth all`).
- A file's whole API before reading it → `graft_file_api` (CLI: `graft skeleton`).
- Orientation in an unfamiliar area → `graft_repo_map` (CLI: `graft map`).

Add `--in repos/<name>/` (CLI) or `in` (MCP) when the repo is already known: it narrows the
result and keeps the query fast, since an unscoped query re-ranks across the whole 26-repo graph
on every call even when the parsed graph itself is cached.

Cross-repo consumers of a federation module aren't edges in the graph — find them with
`graft grep "<alias>/<Module>"` (for example `graft grep "mfdCommon/Hooks"`). Providers,
`@cloudbeds/*` packages, and the full repo roster live in the generated `xrepo-*` nodes — ask
`graft ask "who consumes ..."` or `graft ask "which repo owns @cloudbeds/..."` to find them.

The index does not cover everything. Reach for plain `grep -rn` instead for:

- Inside `mfd`, everything except `classes/`, `symfony-flex/src/`, and `migrations/` (its test
  trees, `public_accessa/`, and `cloudbeds-sdk/` are excluded).
- Inside `bookingengine-front` and `gx-whistle-guest`, everything outside `src/`.
- Any repo not listed in `.claude/selected-repos.txt`.
- Any repo that lives outside `repos/` (the `REPO_SOURCES=external` case).

Run `./cb graft dirs` for the exact, current list of indexed paths.

The index reflects the last build, not necessarily edits made earlier in this same turn — treat a
graft answer as possibly one turn behind your own uncommitted changes.
