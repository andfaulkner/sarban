#!/usr/bin/env node
/**
 * Publish ./out (index.json + catalog/<env>-<id>.json) to the automation-hub
 * `hub/properties` branch — the canonical store the automation-hub Property UI
 * + the skill read. Uses the GitHub git-data API (blobs-via-tree, one commit);
 * NO local checkout, so it never collides with other branches/worktrees.
 *
 * Auth: GITHUB_TOKEN (from $ENV_SECRETS_FILE) or `gh auth token`.
 * Usage: node publish-hub.mjs   (run after build-catalog / enrich)
 */
import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { execSync } from 'node:child_process';

const HERE = resolve(process.argv[1], '..');
const OUT = join(HERE, 'out');
const REPO = 'cloudbeds/automation-hub';
const BRANCH = 'hub/properties';
const DEST = 'properties'; // dir within the branch

let token = process.env.GITHUB_TOKEN;
if (!token) { try { token = execSync('gh auth token', { encoding: 'utf8' }).trim(); } catch {} }
if (!token) { console.error('no GITHUB_TOKEN / gh auth token'); process.exit(1); }

async function gh(method, path, body) {
  const r = await fetch(`https://api.github.com/repos/${REPO}${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}`, Accept: 'application/vnd.github+json', 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await r.text();
  if (!r.ok && r.status !== 404) throw new Error(`${method} ${path} -> ${r.status}: ${text.slice(0, 300)}`);
  return { status: r.status, json: text ? JSON.parse(text) : null };
}

if (!existsSync(join(OUT, 'index.json'))) { console.error('no out/index.json — run build-catalog first'); process.exit(1); }

// gather files -> tree entries with inline content (one tree call, implicit blobs)
const files = [{ path: `${DEST}/index.json`, content: readFileSync(join(OUT, 'index.json'), 'utf8') }];
for (const f of readdirSync(join(OUT, 'catalog')).filter((x) => x.endsWith('.json'))) {
  files.push({ path: `${DEST}/catalog/${f}`, content: readFileSync(join(OUT, 'catalog', f), 'utf8') });
}

// resolve base commit: branch HEAD, else default branch HEAD (creating the branch)
const repo = (await gh('GET', '')).json;
const def = repo.default_branch;
let baseSha;
let branchExists = true;
const ref = await gh('GET', `/git/ref/heads/${BRANCH}`);
if (ref.status === 404) { branchExists = false; baseSha = (await gh('GET', `/git/ref/heads/${def}`)).json.object.sha; }
else baseSha = ref.json.object.sha;
const baseCommit = (await gh('GET', `/git/commits/${baseSha}`)).json;

console.log(`publishing ${files.length} files -> ${REPO}@${BRANCH} (base ${baseSha.slice(0, 7)}, branch ${branchExists ? 'exists' : 'NEW'})`);

// base_tree keeps files not in `files`, so a parser fix that drops ids would leave STALE
// property JSON on the branch. Delete remote catalog orphans (blob sha:null) to match out/.
const treeEntries = files.map((f) => ({ path: f.path, mode: '100644', type: 'blob', content: f.content }));
if (branchExists) {
  const keep = new Set(files.map((f) => f.path));
  const remote = (await gh('GET', `/git/trees/${baseCommit.tree.sha}?recursive=1`)).json;
  let orphans = 0;
  for (const item of remote?.tree || []) {
    if (item.type === 'blob' && item.path.startsWith(`${DEST}/catalog/`) && !keep.has(item.path)) {
      treeEntries.push({ path: item.path, mode: '100644', type: 'blob', sha: null });
      orphans++;
    }
  }
  if (orphans) console.log(`deleting ${orphans} remote orphan catalog files`);
}

const tree = (await gh('POST', '/git/trees', { base_tree: baseCommit.tree.sha, tree: treeEntries })).json;

const commit = (await gh('POST', '/git/commits', {
  message: `chore(properties): refresh catalog (${files.length - 1} properties)`,
  tree: tree.sha,
  parents: [baseSha],
})).json;

if (branchExists) await gh('PATCH', `/git/refs/heads/${BRANCH}`, { sha: commit.sha });
else await gh('POST', '/git/refs', { ref: `refs/heads/${BRANCH}`, sha: commit.sha });

console.log(`done: ${commit.sha.slice(0, 7)} on ${BRANCH}`);
console.log(`https://github.com/${REPO}/tree/${BRANCH}/${DEST}`);
