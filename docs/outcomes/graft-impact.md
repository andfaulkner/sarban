GRAFT IMPACT
============

Fewer tokens? Yes, for anything that starts with "where is / how does / who calls"

- Before, locating code across 22 repos meant Grep and Read sprawl: several greps, then whole files read to find the right span. Now one graft ask --source returns ranked repos/<name>/path:Lx-Ly with the code inlined, graft skeleton gives a file's API in ~200 tokens, and graft callers --depth all gives edges that used to cost a dozen greps. Graft's own SWE-bench numbers are about 23% fewer tokens; expect the biggest wins on cross-repo work here, because graft grep "mfdCommon/Hooks" replaces a per-repo grep loop.
- Small cost the other way: every prompt now gets a pointers-only injection (a few hundred tokens), and the session-start repo map is injected once. Net positive unless a task is pure editing of a file you already named.

Less time? Mixed, and this is the part to watch

- Inside a task: fewer tool round-trips, so faster.
- Per turn: the prompt hook runs before every prompt and takes about 3.5 s. The post-edit hook runs after every Edit/Write and takes about 8.7 s (it parses the 173 MB wiring.json in-process; no trim fixed that, which is why Step 4 recorded that target as missed). A 20-edit task now pays roughly 3 minutes of hook time. If that grates, the knob is removing the post-edit hook block from .claude/settings.json: you lose the blast-radius note after edits, and the Stop hook's background sync stops firing, but Claude's own graft CLI calls still auto-refresh the graph, so answers stay current.
- Each ask spawns a 2.2 GB process. One interactive session is fine; several parallel background agents or chain steps on this workspace will stack those, so watch memory when running many at once.
- The first query after a big branch switch across repos (./cb checkout dev) re-extracts every changed file and will be slow once.

Higher-quality answers? Yes on location and impact, unchanged on "why"

- Better: exact file:line citations, precomputed call edges before a rename or signature change, --in repos/<name>/ scoping, fair ranking so mfd's 8k classes do not drown mfd-remotes, and the xrepo-* bridge nodes answer "who consumes X / which repo owns @cloudbeds/Y" in one call instead of a guess.
- Unchanged: conceptual and historical questions. No --deep means no LLM prose about invariants or intent; that still comes from CLAUDE.md files, docs, Unblocked, and reading code.
- One new failure mode to know about: graft confidently reports "no hits" for anything outside the index. That now includes mfd's tests/, tests-phpunit11/, tests-api/, application/, public_accessa/, cloudbeds-sdk/, the non-src/ parts of bookingengine-front and gx-whistle-guest, and any repo not selected or living outside repos/. The skill tells Claude to fall back to grep -rn for unindexed files and CLAUDE.md lists what is excluded, but if you see Claude conclude "this does not exist" about legacy CodeIgniter code or a test, that is the cause.

Looping on already-failed fixes? Not directly

That is a reasoning and memory problem, and graft is retrieval. It helps at the edges: fewer wrong hypotheses about what calls what, graft blast shows what a diff actually touches, and the prompt injection drops pointers it already injected this session, so it will not keep re-feeding the same context. It will not remember that approach A failed. The existing investigation-discipline rules in CLAUDE.md (enumerate hypotheses, mark disproven vs inconclusive, pivot) remain what addresses that.

Other visible differences

- Replies end with a 🌱 graft saved ~N tokens tally when graft was used; the statusline shows node/edge counts, sync state, and running savings.
- Session start prints the repo map and, when .claude/selected-repos.txt drifts from the index, graft: index built for a different repo selection - run ./cb graft build. The 0.16 → 0.18 nag is gone.
- The graft MCP server now connects, so graft_find_code and friends are available alongside
- git status in ai-workspace always shows ?? repos/; git add -A / git add . at the root is bnd a commit containing a gitlink is refused.
- ./cb setup and ./cb regenerate-context --graft rebuild the index; ./cb graft status|build|ols. The bridge nodes only regenerate on ./cb graft build or ./cb graft nodes, so after
  someone changes a federation exposes/remotes block, run one of those to keep the cross-rep
- Opening Claude Code directly inside repos/<name> still finds this graph for CLI queries (gst index), but the hooks and injection only run in workspace-root sessions.

Net: expect fewer, better-aimed reads and much stronger cross-repo answers, at the price of  per prompt and per edit. The post-edit hook cost is the one thing I would re-evaluate after a week of real use.