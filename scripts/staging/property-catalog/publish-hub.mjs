#!/usr/bin/env node
/**
 * Publish ./out (index.json + catalog/<env>-<id>.json) to
 * cloudbeds/automation-hub-data — the canonical store the automation-hub
 * Property UI + the skill read. Uses the GitHub git-data API (blobs-via-tree,
 * one commit); NO local checkout, so it never collides with other
 * branches/worktrees.
 *
 * The data repo requires review on `main`, so this opens a PULL REQUEST rather
 * than pushing. The catalog is curated there, and a bulk refresh that silently
 * overwrote 180-odd hand-checked records is exactly what that review is for.
 *
 * Auth: GITHUB_TOKEN (from $ENV_SECRETS_FILE) or `gh auth token`.
 * Usage: node publish-hub.mjs   (run after build-catalog / enrich)
 */
import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { execSync } from 'node:child_process';

const HERE = resolve(process.argv[1], '..');
const OUT = join(HERE, 'out');
const REPO = 'cloudbeds/automation-hub-data';
const BASE = 'main';
const DEST = 'properties'; // dir within the repo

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

// A second-resolution stamp still collides on a retry or a concurrent run, and
// POST /git/refs then 422s and the run exits without a PR. The suffix makes the
// name unique; the retry covers the collision that remains possible.
function branchName(prefix) {
  const stamp = new Date().toISOString().replace(/[:-]/g, '').replace('T', '-').slice(0, 15);
  const suffix = Math.random().toString(36).slice(2, 8);
  return `${prefix}-${stamp}-${suffix}`;
}

async function createBranch(prefix, sha) {
  let lastError;
  for (let attempt = 0; attempt < 3; attempt++) {
    const branch = branchName(prefix);
    const res = await gh('POST', '/git/refs', { ref: `refs/heads/${branch}`, sha });
    if (res.status < 300) return branch;
    lastError = `${res.status} ${JSON.stringify(res.json)}`;
    if (res.status !== 422) break;
  }
  throw new Error(`could not create a branch after 3 attempts: ${lastError}`);
}

if (!existsSync(join(OUT, 'index.json'))) { console.error('no out/index.json — run build-catalog first'); process.exit(1); }

// gather files -> tree entries with inline content (one tree call, implicit blobs)
const files = [{ path: `${DEST}/index.json`, content: readFileSync(join(OUT, 'index.json'), 'utf8') }];
for (const f of readdirSync(join(OUT, 'catalog')).filter((x) => x.endsWith('.json'))) {
  files.push({ path: `${DEST}/catalog/${f}`, content: readFileSync(join(OUT, 'catalog', f), 'utf8') });
}

// Every refresh branches from `main`, so the PR diff is exactly what changed.
const baseSha = (await gh('GET', `/git/ref/heads/${BASE}`)).json.object.sha;
const baseCommit = (await gh('GET', `/git/commits/${baseSha}`)).json;

console.log(`publishing ${files.length} files -> ${REPO} (base ${baseSha.slice(0, 7)} on ${BASE})`);

// base_tree keeps files not in `files`, so a parser fix that drops ids would leave STALE
// property JSON on the branch. Delete remote catalog orphans (blob sha:null) to match out/.
const treeEntries = files.map((f) => ({ path: f.path, mode: '100644', type: 'blob', content: f.content }));
{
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

const BRANCH = await createBranch('properties/refresh', commit.sha);

const pr = (await gh('POST', '/pulls', {
  title: `chore(properties): refresh catalog (${files.length - 1} properties)`,
  head: BRANCH,
  base: BASE,
  body: [
    `Regenerated from \`scripts/staging/property-catalog\` in ai-workspace.`,
    '',
    `${files.length - 1} property records plus \`index.json\`. Any catalog file no longer produced by the build is deleted in this diff, so the PR is the full picture of what the refresh changes.`,
  ].join('\n'),
})).json;

console.log(`done: ${commit.sha.slice(0, 7)} on ${BRANCH}`);
console.log(pr.html_url ?? `https://github.com/${REPO}/tree/${BRANCH}/${DEST}`);
