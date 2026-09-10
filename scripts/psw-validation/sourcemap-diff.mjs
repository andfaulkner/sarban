#!/usr/bin/env node
// Compare two webpack source maps by their embedded sourcesContent.
// Prints, per source file that ended up in the bundle, whether it is unchanged,
// changed, added, or removed between the two builds. Test-id-only changes are
// reported separately so real behaviour changes stand out.
//
// Usage: sourcemap-diff.mjs <base.map> <head.map> [--out report.md]

import { readFileSync, writeFileSync } from 'node:fs';

const [basePath, headPath, ...rest] = process.argv.slice(2);
if (!basePath || !headPath) {
  console.error('usage: sourcemap-diff.mjs <base.map> <head.map> [--out report.md]');
  process.exit(2);
}
const outIdx = rest.indexOf('--out');
const outPath = outIdx >= 0 ? rest[outIdx + 1] : null;

const TEST_ID_LINE = /data-testid|TEST_IDS|testIds|psdk-|ptok-/;

const load = p => {
  const m = JSON.parse(readFileSync(p, 'utf8'));
  const map = new Map();
  (m.sources || []).forEach((s, i) => {
    const key = s.replace(/^webpack:\/\/[^/]*\//, '').replace(/\?.*$/, '');
    map.set(key, (m.sourcesContent || [])[i] ?? null);
  });
  return map;
};

const base = load(basePath);
const head = load(headPath);

const classify = (a, b) => {
  const al = a.split('\n');
  const bl = b.split('\n');
  const aSet = new Set(al);
  const bSet = new Set(bl);
  const removed = al.filter(l => !bSet.has(l));
  const added = bl.filter(l => !aSet.has(l));
  const changed = removed.length + added.length;
  const testIdOnly =
    changed > 0 && [...removed, ...added].every(l => TEST_ID_LINE.test(l) || l.trim() === '');
  return { changed, testIdOnly, added: added.length, removed: removed.length };
};

const rows = [];
const keys = new Set([...base.keys(), ...head.keys()]);
for (const k of [...keys].sort()) {
  const a = base.get(k);
  const b = head.get(k);
  if (a === undefined) rows.push({ file: k, status: 'ADDED', added: (b || '').split('\n').length, removed: 0 });
  else if (b === undefined) rows.push({ file: k, status: 'REMOVED', added: 0, removed: (a || '').split('\n').length });
  else if (a === b) rows.push({ file: k, status: 'same', added: 0, removed: 0 });
  else {
    const c = classify(a || '', b || '');
    rows.push({ file: k, status: c.testIdOnly ? 'test-id only' : 'CHANGED', added: c.added, removed: c.removed });
  }
}

const same = rows.filter(r => r.status === 'same').length;
const diff = rows.filter(r => r.status !== 'same');
const isOwn = f => !/node_modules/.test(f);

let md = `Sources in bundle: base ${base.size}, head ${head.size}. Unchanged: ${same}. Differing: ${diff.length}.\n\n`;
md += '| Source | Status | +lines | -lines |\n| --- | --- | --- | --- |\n';
for (const r of diff.sort((x, y) => (isOwn(y.file) ? 1 : 0) - (isOwn(x.file) ? 1 : 0) || x.file.localeCompare(y.file))) {
  md += `| \`${r.file}\` | ${r.status} | ${r.added} | ${r.removed} |\n`;
}
const depDiffs = diff.filter(r => !isOwn(r.file));
md += `\nDependency (node_modules) sources differing: ${depDiffs.length}.\n`;

if (outPath) writeFileSync(outPath, md);
process.stdout.write(md);
