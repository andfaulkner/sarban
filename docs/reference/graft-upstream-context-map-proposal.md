# Upstream issue draft: let workspace mode put a child's context dir outside the child

Status: drafted 2026-09-15, not yet posted. Andrew posts this to `trailhq/Graft` as a GitHub issue
(`gh issue create -R trailhq/Graft`). Source: `docs/investigations/graft-workspace-integration-plan-2026-09-10.md`,
Phase 3 (decisions 13-14, Step 12/14 status sections).

## Suggested title

Workspace mode: let a child repo's context dir live outside the child (`GRAFT_CONTEXT_MAP` or a
per-child `contextDir`)

## Suggested issue body

Graft's workspace mode (a root with git-repo children, `workspace.json` listing them) is a great
fit for a meta-repo that wraps several independently-owned repos it doesn't control the
`.gitignore` of. The one thing that doesn't work in that setup: `contextDirFor`
(`dist/context/node-file.js`) always resolves a child's context dir to `<child>/graft`, written
inside the child repo itself.

For a child repo that isn't yours to modify — someone else's checkout, a company monorepo you
only read — writing into it is a problem two ways:

1. **The child repo's own tooling doesn't know to leave it alone.** We hit this concretely with
   Biome: it follows symlinks and only reads `.gitignore`, never `.git/info/exclude`, so a
   `<child>/graft` directory (real or symlinked) gets linted and formatted as part of the child
   repo's own `npm run lint`. Adding `.git/info/exclude` entries doesn't help; adding `.gitignore`
   entries means editing a file you don't own, in a repo you don't control, for every child, for
   every developer.
2. **The parent's own `.gitignore` has to stay deny-all.** Our parent workspace ignores
   everything under `repos/` by policy (nested clones must never be `git add`-able as gitlinks by
   accident) — but graft's own `ensureGitignored()` step wants to write its context dir under a
   directory it treats as trackable, which fights that policy.

## Proposal

Add an escape hatch that lets a `contextDir` for a child map outside the child's own tree:

- **Option A — env var.** `GRAFT_CONTEXT_MAP="<from>=<to>"`: when a resolved root path equals or
  is under `<from>`, `contextDirFor` returns `<to>/<relative-path-under-from>` (the workspace root
  itself maps to `<to>/_workspace`) instead of `<root>/graft`.
- **Option B — `workspace.json` field.** A per-child `contextDir` (absolute or workspace-relative)
  in the `children` array of `workspace.json`, read by `contextDirFor` in place of the default.

Either shape is fine; the env var is simpler to wire from a wrapper script (no per-child
`workspace.json` edits needed as children come and go), the `workspace.json` field is more
explicit and doesn't need every graft invocation to carry the env var. We'd take either.

## What we did instead (temporary, would drop this if upstream ships the above)

A 12-line patch to `contextDirFor`, applied via `patch-package` on `postinstall`
(`patches/@nanonets+graft+0.18.0.patch` in our repo):

```diff
diff --git a/node_modules/@nanonets/graft/dist/context/node-file.js b/node_modules/@nanonets/graft/dist/context/node-file.js
index c6549a9..7d5e458 100644
--- a/node_modules/@nanonets/graft/dist/context/node-file.js
+++ b/node_modules/@nanonets/graft/dist/context/node-file.js
@@ -22,7 +22,7 @@
  * LLM and without re-reading every node body.
  */
 import { readFileSync, writeFileSync, mkdirSync, existsSync, readdirSync, rmSync } from "node:fs";
-import { join } from "node:path";
+import { join, resolve as __pathResolve } from "node:path";
 import matter from "gray-matter";
 import { contentHash, normalizeName } from "../util/id.js";
 import { relPosix, stripTrailingSlashes } from "../util/paths.js";
@@ -60,6 +60,23 @@ export function digestSources(sources) {
 export function contextDirFor(root, override) {
     if (override)
         return override;
+    // GRAFT_CONTEXT_MAP="<from>=<to>" redirects a child repo's graph out of the
+    // repo itself (ai-workspace: keeps repos/<child>/graft from ever existing,
+    // so a gitignored child repo stays untouched). <from> maps to <to>/_workspace;
+    // anything under <from>/ maps to <to>/<first path segment under from>.
+    const map = process.env.GRAFT_CONTEXT_MAP;
+    if (map) {
+        const eq = map.indexOf("=");
+        if (eq !== -1) {
+            const from = map.slice(0, eq);
+            const to = map.slice(eq + 1);
+            const abs = __pathResolve(root);
+            if (abs === from)
+                return join(to, "_workspace");
+            if (abs.startsWith(from + "/"))
+                return join(to, abs.slice(from.length + 1).split("/")[0]);
+        }
+    }
     return join(root, "graft");
 }
 /**
```

Verified: with `GRAFT_CONTEXT_MAP=<ws>/repos=<ws>/graft/children` set, both children build into
`graft/children/<name>/`, `git status` in each child repo stays empty, no `graft/`, `.graft/`,
`.gitignore`, or `.ignore` is written into any child repo (`ensureGitignored` correctly no-ops
once the context dir resolves outside the child's root), and federated `ask`/`--in`/`check`/`map`
from the parent all work as expected.

This is a workaround, not a fix — it breaks on any graft upgrade that renames or restructures
`contextDirFor`, and every developer on the workspace inherits the patch via `postinstall`. We'd
drop it the day either option above ships.
