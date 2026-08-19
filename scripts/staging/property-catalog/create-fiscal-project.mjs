#!/usr/bin/env node
/**
 * Create the "Fiscal Documents" project in cloudbeds/automation-hub-data
 * branch, with the FISDOC test properties attached (suitableProperties) + a link to the
 * FISDOC Testing Confluence page. Adds the project to
 * cloudbeds-projects/projects/index.json and creates
 * cloudbeds-projects/projects/fiscal-documents/project.json.
 *
 * The data repo requires review on `main`, so this opens a pull request.
 *
 * Auth: GITHUB_TOKEN / gh auth token. Git-data API (no checkout).
 */
import { readFileSync, readdirSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { execSync } from 'node:child_process';

const HERE = resolve(process.argv[1], '..');
const CATALOG = join(HERE, 'out', 'catalog');
const REPO = 'cloudbeds/automation-hub-data';
const BRANCH = 'main';
const DEST = 'cloudbeds-projects/projects';
const FISDOC_PAGE = 'https://cloudbeds.atlassian.net/wiki/spaces/FISDOC/pages/4126736387/Testing';

let token = process.env.GITHUB_TOKEN;
if (!token) { try { token = execSync('gh auth token', { encoding: 'utf8' }).trim(); } catch {} }
if (!token) { console.error('no token'); process.exit(1); }
async function gh(method, path, body) {
  const r = await fetch(`https://api.github.com/repos/${REPO}${path}`, {
    method, headers: { Authorization: `Bearer ${token}`, Accept: 'application/vnd.github+json', 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  });
  const t = await r.text();
  if (!r.ok && r.status !== 404) throw new Error(`${method} ${path} -> ${r.status}: ${t.slice(0, 300)}`);
  return { status: r.status, json: t ? JSON.parse(t) : null };
}
// build suitableProperties from FISDOC-sourced catalog entries
const suitableProperties = [];
for (const f of readdirSync(CATALOG).filter((x) => x.endsWith('.json'))) {
  const e = JSON.parse(readFileSync(join(CATALOG, f), 'utf8'));
  if (!(e.sources || []).includes('confluence:4126736387')) continue;
  suitableProperties.push({ propertyId: e.id, env: e.env, name: e.name || undefined, url: e.url });
}
suitableProperties.sort((a, b) => (a.env + (a.name || a.propertyId)).localeCompare(b.env + (b.name || b.propertyId)));
console.log(`attaching ${suitableProperties.length} FISDOC properties`);

const project = {
  $schema: '../../schema/project.schema.json',
  id: 'fiscal-documents',
  name: 'Fiscal Documents',
  description: 'Fiscal compliance documents (receipts / invoices) across countries — the FISDOC domain. Generates and transmits legally-required fiscal records per country regulation (Spain TicketBAI/VERI*FACTU, Italy, Portugal Moloni, Germany Fiskaly, Austria, etc.). The attached test properties cover the fiscalized / non-fiscalized flows per country.',
  type: 'microservice',
  status: 'active',
  category: 'reporting',
  icon: 'fa-solid fa-file-invoice',
  jira: { project: 'FISDOC', board: 'https://cloudbeds.atlassian.net/browse/FISDOC' },
  confluence: { spaceKey: 'FISDOC', pages: [{ title: 'Testing', url: FISDOC_PAGE }] },
  externalLinks: [{ label: 'FISDOC Testing (test properties + flows)', url: FISDOC_PAGE }],
  suitableProperties,
  createdAt: '2026-07-01T00:00:00Z',
  updatedAt: '2026-07-01T00:00:00Z',
};

const indexEntry = { id: 'fiscal-documents', name: 'Fiscal Documents', type: 'microservice', status: 'active', icon: 'fa-solid fa-file-invoice' };

// read current index.json on the branch
const ref = await gh('GET', `/git/ref/heads/${BRANCH}`);
if (ref.status === 404) { console.error(`branch ${BRANCH} not found`); process.exit(1); }
const headSha = ref.json.object.sha;
const headCommit = (await gh('GET', `/git/commits/${headSha}`)).json;
const idxFile = await gh('GET', `/contents/${DEST}/index.json?ref=${BRANCH}`);
const index = JSON.parse(Buffer.from(idxFile.json.content, 'base64').toString('utf8'));
const arr = index.projects || index;
const existing = arr.findIndex((p) => p.id === 'fiscal-documents');
if (existing >= 0) arr[existing] = indexEntry; else arr.push(indexEntry);
if (Array.isArray(index.projects)) index.projects = arr; // keep wrapper shape

const tree = (await gh('POST', '/git/trees', {
  base_tree: headCommit.tree.sha,
  tree: [
    { path: `${DEST}/index.json`, mode: '100644', type: 'blob', content: `${JSON.stringify(index, null, 2)}\n` },
    { path: `${DEST}/fiscal-documents/project.json`, mode: '100644', type: 'blob', content: `${JSON.stringify(project, null, 2)}\n` },
  ],
})).json;
const commit = (await gh('POST', '/git/commits', {
  message: `feat(projects): add Fiscal Documents project (${suitableProperties.length} test properties + FISDOC testing link)`,
  tree: tree.sha, parents: [headSha],
})).json;
// Same collision guard as publish-hub.mjs: a stamp alone repeats on a retry.
let head;
for (let attempt = 0; attempt < 3; attempt++) {
  const stamp = new Date().toISOString().replace(/[:-]/g, '').replace('T', '-').slice(0, 15);
  head = `projects/fiscal-documents-${stamp}-${Math.random().toString(36).slice(2, 8)}`;
  const res = await gh('POST', '/git/refs', { ref: `refs/heads/${head}`, sha: commit.sha });
  if (res.status < 300) break;
  if (res.status !== 422 || attempt === 2) throw new Error(`could not create ${head}: ${res.status}`);
}
const pr = (await gh('POST', '/pulls', {
  title: `feat(projects): add Fiscal Documents project`,
  head,
  base: BRANCH,
  body: 'Generated by scripts/staging/property-catalog/create-fiscal-project.mjs in ai-workspace.',
})).json;
console.log(`done: ${commit.sha.slice(0, 7)} on ${head}`);
console.log(pr.html_url ?? `https://github.com/${REPO}/tree/${head}/${DEST}`);
