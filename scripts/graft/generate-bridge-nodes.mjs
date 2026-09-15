#!/usr/bin/env node
/**
 * generate-bridge-nodes.mjs — cross-repo bridge nodes for the graft graph
 *
 * Graft's resolver only follows relative imports (`resolveImport`, see
 * dist/graph/resolve.js), so it never turns a Module Federation alias
 * (`mfdCommon/Hooks`) or an npm package (`@cloudbeds/ui-library`) into a graph
 * edge. This script fills that gap deterministically: it reads each selected
 * repo's federation config and package.json, ripgreps the other selected
 * repos for who imports what, and writes plain concept nodes graft's `ask`
 * already knows how to rank — a top-level `graft/xrepo-*.md` with a `slug` in
 * its frontmatter is never mistaken for a per-file card (see
 * dist/context/node-file.js's `isRootFileCard`), and `ask`'s corpus loader
 * (dist/ask/ask.js's `loadCorpus`) reads any such file directly.
 *
 * Federation mode (decision 17 of the plan): each repo is its own child graph
 * under `graft/children/<name>/`, so a node belongs in the directory of the
 * repo it documents — a federation-provider or package node goes into its
 * owning repo's own child dir, and `covers:` pointers are child-relative (no
 * `repos/<name>/` prefix). The roster and integration-map nodes cover every
 * repo, not one, so they go into `mfd-root`'s child dir when selected, else
 * `mfd-remotes`, else the alphabetically first selected+present child.
 *
 * Idempotent: every run deletes all existing `xrepo-*.md` under every child
 * dir in `graft/children/` first, so a repo that leaves the selection (or
 * stops being the roster's target repo) loses its stale bridge nodes on the
 * next run.
 *
 * Usage:
 *   node scripts/graft/generate-bridge-nodes.mjs
 *   ./cb graft nodes
 */
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, unlinkSync, writeFileSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url));
const WORKSPACE = join(SCRIPT_DIR, '..', '..');
const CLAUDE_DIR = join(WORKSPACE, '.claude');
const REPOS_DIR = join(WORKSPACE, 'repos');
const STORE_DIR = join(WORKSPACE, 'graft', 'children');
const WS_DIR = join(STORE_DIR, '_workspace');
const WORKSPACE_JSON = join(WS_DIR, 'workspace.json');
const GENERATED_BY = 'scripts/graft/generate-bridge-nodes.mjs';

const CONFIG_CANDIDATES = [
  'webpack.config.ts',
  'webpack.config.js',
  'rspack.config.ts',
  'rspack.config.js',
  'rsbuild.config.ts',
  'module-federation.config.ts',
];

// ─── Small file readers ──────────────────────────────────────────────────────

/** Reads a plain list file (one entry per line, blank lines and `#` comments dropped). */
function readListFile(path) {
  if (!existsSync(path)) return [];
  return readFileSync(path, 'utf8')
    .split('\n')
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith('#'));
}

/** Reads a `<key>\t<value>` file into a Map, same convention as base-branches.txt etc. */
function readTabFile(path) {
  const map = new Map();
  for (const line of readListFile(path)) {
    const idx = line.indexOf('\t');
    if (idx === -1) continue;
    map.set(line.slice(0, idx).trim(), line.slice(idx + 1).trim());
  }
  return map;
}

function readJson(path) {
  try {
    return JSON.parse(readFileSync(path, 'utf8'));
  } catch {
    return null;
  }
}

// ─── Federation config scanning (tolerant, not a full parser) ───────────────

/**
 * Finds the index of the `}` matching the `{` at `openIndex`, skipping over
 * string/template literals and comments so a `${...}` interpolation or a
 * `// {` in a comment can't desynchronize the depth count. Braces nested
 * inside a template-literal interpolation are treated as inert (the config
 * files this reads only interpolate a bare identifier), which keeps this a
 * tolerant scan rather than a real parser.
 */
function findMatchingBrace(content, openIndex) {
  let depth = 0;
  let state = 'code';
  const n = content.length;
  for (let i = openIndex; i < n; i++) {
    const ch = content[i];
    if (state === 'code') {
      if (ch === '/' && content[i + 1] === '/') {
        const nl = content.indexOf('\n', i);
        i = nl === -1 ? n : nl;
        continue;
      }
      if (ch === '/' && content[i + 1] === '*') {
        const end = content.indexOf('*/', i + 2);
        i = end === -1 ? n - 1 : end + 1;
        continue;
      }
      if (ch === "'") {
        state = 'squote';
        continue;
      }
      if (ch === '"') {
        state = 'dquote';
        continue;
      }
      if (ch === '`') {
        state = 'backtick';
        continue;
      }
      if (ch === '{') {
        depth++;
        continue;
      }
      if (ch === '}') {
        depth--;
        if (depth === 0) return i;
        continue;
      }
      continue;
    }
    if (state === 'squote' || state === 'dquote') {
      if (ch === '\\') {
        i++;
        continue;
      }
      if ((state === 'squote' && ch === "'") || (state === 'dquote' && ch === '"')) state = 'code';
      continue;
    }
    if (state === 'backtick') {
      if (ch === '\\') {
        i++;
        continue;
      }
      if (ch === '`') state = 'code';
      continue;
    }
  }
  return -1;
}

/** 1-based line number of character index `idx` in `content`. */
function lineOf(content, idx) {
  let line = 1;
  for (let i = 0; i < idx && i < content.length; i++) {
    if (content[i] === '\n') line++;
  }
  return line;
}

/** Parses `key: value,` lines inside an object literal's interior into {key, value, line}. */
function parseEntries(interior, blockStartLine) {
  const entryRe = /^\s*(?:'([^']*)'|"([^"]*)"|([A-Za-z_$][\w$]*))\s*:\s*(.+?)\s*,?\s*$/;
  const entries = [];
  interior.split('\n').forEach((raw, i) => {
    const trimmed = raw.trim();
    if (!trimmed) return;
    if (trimmed.startsWith('//') || trimmed.startsWith('/*') || trimmed.startsWith('*')) return;
    const m = entryRe.exec(raw);
    if (!m) return;
    const key = m[1] ?? m[2] ?? m[3];
    const value = m[4].trim().replace(/\s*\/\/.*$/, '');
    if (!value) return;
    entries.push({ key, value, line: blockStartLine + i });
  });
  return entries;
}

/** Finds `<keyword>: { ... }` in `content` and returns its entries + line range, or null. */
function extractBlock(content, keyword) {
  const re = new RegExp(`\\b${keyword}\\s*:\\s*\\{`);
  const m = re.exec(content);
  if (!m) return null;
  const openBraceIdx = m.index + m[0].length - 1;
  const closeBraceIdx = findMatchingBrace(content, openBraceIdx);
  if (closeBraceIdx === -1) return null;
  const startLine = lineOf(content, m.index);
  const endLine = lineOf(content, closeBraceIdx);
  const interior = content.slice(openBraceIdx + 1, closeBraceIdx);
  return { entries: parseEntries(interior, startLine), startLine, endLine };
}

/** First existing federation config file candidate for a repo dir, or null. */
function findConfigFile(repoDir) {
  for (const candidate of CONFIG_CANDIDATES) {
    if (existsSync(join(repoDir, candidate))) return candidate;
  }
  return null;
}

// ─── Alias / package name shaping ────────────────────────────────────────────

/** "mfdCommonExternals" -> "mfd-common-externals". */
function camelToKebab(s) {
  return s.replace(/([a-z0-9])([A-Z])/g, '$1-$2').toLowerCase();
}

/** Filesystem/frontmatter-safe slug: lowercase, non-alnum runs collapsed to `-`. */
function slugify(s) {
  return s
    .replace(/^@/, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

/**
 * Best-effort target repo for a federation remote: prefer a repo name quoted
 * literally in the remote's value expression (e.g. `promiseBasedRemote('mfd-common-externals')`),
 * else fall back to converting the alias itself from camelCase to kebab-case
 * (the convention every remote alias in this codebase follows).
 */
function deriveTargetRepo(alias, value, knownRepoNames) {
  for (const name of knownRepoNames) {
    if (value.includes(`'${name}'`) || value.includes(`"${name}"`)) return name;
  }
  return camelToKebab(alias);
}

function escapeRegex(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

// ─── Consumer counting (rg, falls back to grep) ──────────────────────────────

let rgAvailable = null;
function haveRg() {
  if (rgAvailable !== null) return rgAvailable;
  try {
    execFileSync('rg', ['--version'], { stdio: 'ignore' });
    rgAvailable = true;
  } catch {
    rgAvailable = false;
  }
  return rgAvailable;
}

function sumCountLines(out) {
  let sum = 0;
  for (const line of out.split('\n')) {
    if (!line) continue;
    const idx = line.lastIndexOf(':');
    if (idx === -1) continue;
    const n = Number.parseInt(line.slice(idx + 1), 10);
    if (!Number.isNaN(n)) sum += n;
  }
  return sum;
}

/** Counts matching lines for any of `patterns` under `dir`, excluding node_modules/dist/build. */
function countMatches(dir, patterns) {
  if (!existsSync(dir)) return 0;
  if (haveRg()) {
    const args = [];
    for (const p of patterns) args.push('-e', p);
    args.push('-c', '--no-heading', '--glob', '!node_modules', '--glob', '!dist', '--glob', '!build', dir);
    try {
      return sumCountLines(execFileSync('rg', args, { encoding: 'utf8' }));
    } catch (err) {
      if (err.status === 1) return 0; // rg: no matches
      throw err;
    }
  }
  const combined = patterns.join('|');
  const args = [
    '-r',
    '-c',
    '-E',
    combined,
    '--exclude-dir=node_modules',
    '--exclude-dir=dist',
    '--exclude-dir=build',
    dir,
  ];
  try {
    return sumCountLines(execFileSync('grep', args, { encoding: 'utf8' }));
  } catch (err) {
    if (err.status === 1) return 0; // grep: no matches
    throw err;
  }
}

function aliasImportPatterns(alias) {
  const a = escapeRegex(alias);
  return [`from '${a}/`, `from "${a}/`, `import\\('${a}/`];
}

function packageImportPatterns(pkg) {
  const p = escapeRegex(pkg);
  return [`from '${p}'`, `from '${p}/`];
}

/** Sorted `{repo, count}[]` of consumers with count > 0, highest first. */
function rankConsumers(counts) {
  return Object.entries(counts)
    .filter(([, count]) => count > 0)
    .map(([repo, count]) => ({ repo, count }))
    .sort((a, b) => b.count - a.count || a.repo.localeCompare(b.repo));
}

// ─── Frontmatter / markdown helpers ──────────────────────────────────────────

function yamlValue(v) {
  return JSON.stringify(v);
}

function frontmatter(fields) {
  const lines = ['---'];
  for (const [key, value] of Object.entries(fields)) {
    if (Array.isArray(value)) {
      if (value.length === 0) {
        lines.push(`${key}: []`);
        continue;
      }
      lines.push(`${key}:`);
      for (const item of value) lines.push(`  - ${yamlValue(item)}`);
    } else {
      lines.push(`${key}: ${yamlValue(value)}`);
    }
  }
  lines.push('---', '');
  return lines.join('\n');
}

function consumersTable(consumers) {
  if (consumers.length === 0) return '_No consumers found among the selected repos._';
  const rows = consumers.map((c) => `| \`${c.repo}\` | ${c.count} |`);
  return ['| Consumer repo | import lines |', '|---|---|', ...rows].join('\n');
}

// ─── Main ────────────────────────────────────────────────────────────────────

function main() {
  if (!existsSync(WORKSPACE_JSON)) {
    console.warn(`[generate-bridge-nodes] ${relative(WORKSPACE, WORKSPACE_JSON)} does not exist yet — nothing to attach bridge nodes to. Run ./cb graft build first.`);
    process.exit(0);
  }

  // Remove every previously generated node first so a repo that left the
  // selection (or a config that stopped exposing anything) leaves no stale
  // node, and so a roster/integration-map node that moved to a different
  // target repo (mfd-root selected/deselected) doesn't leave a duplicate
  // behind in its old home.
  if (existsSync(STORE_DIR)) {
    for (const childName of readdirSync(STORE_DIR)) {
      const childDir = join(STORE_DIR, childName);
      let entries;
      try {
        entries = readdirSync(childDir);
      } catch {
        continue; // not a directory (shouldn't happen, but never fail cleanup over it)
      }
      for (const entry of entries) {
        if (entry.startsWith('xrepo-') && entry.endsWith('.md')) {
          unlinkSync(join(childDir, entry));
        }
      }
    }
  }

  const selectedRepos = readListFile(join(CLAUDE_DIR, 'selected-repos.txt'));
  const selectedRepoPaths = readTabFile(join(CLAUDE_DIR, 'selected-repo-paths.txt'));
  const baseBranches = readTabFile(join(CLAUDE_DIR, 'base-branches.txt'));
  const oneliners = readTabFile(join(CLAUDE_DIR, 'repo-oneliners.txt'));
  const integrationMap = readJson(join(CLAUDE_DIR, 'integration-map', 'integration-data.json'));

  const knownRepoNames = new Set(existsSync(REPOS_DIR) ? readdirSync(REPOS_DIR) : []);

  /** @type {{name: string, dir: string, relDir: string, storeDir: string}[]} */
  const repos = [];
  for (const name of selectedRepos) {
    const dir = selectedRepoPaths.get(name) ?? join(REPOS_DIR, name);
    if (!existsSync(dir)) {
      console.warn(`[generate-bridge-nodes] skipping ${name} — not on disk (${dir})`);
      continue;
    }
    repos.push({ name, dir, relDir: relative(WORKSPACE, dir), storeDir: join(STORE_DIR, name) });
  }

  if (repos.length === 0) {
    console.warn('[generate-bridge-nodes] no selected+present repos — nothing to attach bridge nodes to.');
    process.exit(0);
  }

  // Target repo for the cross-cutting roster and integration-map nodes
  // (decision 17): mfd-root when selected, else mfd-remotes, else the
  // alphabetically first selected+present repo.
  const rosterTarget =
    repos.find((r) => r.name === 'mfd-root') ??
    repos.find((r) => r.name === 'mfd-remotes') ??
    [...repos].sort((a, b) => a.name.localeCompare(b.name))[0];

  // ── Pass 1: read each repo's federation config (or fall back to the
  // integration map when a config file exists but the scan finds nothing). ──
  const federationByRepo = new Map();
  for (const repo of repos) {
    const configFile = findConfigFile(repo.dir);
    if (!configFile) continue; // not a federation participant

    const content = readFileSync(join(repo.dir, configFile), 'utf8');
    const exposesBlock = extractBlock(content, 'exposes');
    const remotesBlock = extractBlock(content, 'remotes');
    const scanFoundNothing = !exposesBlock?.entries.length && !remotesBlock?.entries.length;

    if (!scanFoundNothing) {
      federationByRepo.set(repo.name, {
        configFile,
        exposes: exposesBlock?.entries ?? [],
        remotes: remotesBlock?.entries ?? [],
        exposesRange: exposesBlock ? [exposesBlock.startLine, exposesBlock.endLine] : null,
        remotesRange: remotesBlock ? [remotesBlock.startLine, remotesBlock.endLine] : null,
        fallback: false,
      });
      continue;
    }

    const fallbackEntry = integrationMap?.federation?.[repo.name];
    const fallbackExposes = fallbackEntry?.exposes ?? {};
    const fallbackRemotes = fallbackEntry?.remotes ?? {};
    federationByRepo.set(repo.name, {
      configFile,
      exposes: Object.entries(fallbackExposes).map(([key, value]) => ({ key, value, line: null })),
      remotes: Object.entries(fallbackRemotes).map(([key, target]) => ({
        key,
        value: typeof target === 'object' ? (target.targetRepo ?? '') : String(target),
        line: null,
      })),
      exposesRange: null,
      remotesRange: null,
      fallback: true,
    });
  }

  // ── Pass 2: derive a target repo for every remote alias seen anywhere, so
  // "who consumes repo X" can be answered regardless of which repo's config
  // the alias was declared in. ──
  /** @type {Map<string, string>} alias -> target repo name */
  const aliasTarget = new Map();
  for (const fed of federationByRepo.values()) {
    for (const { key: alias, value } of fed.remotes) {
      if (!aliasTarget.has(alias)) {
        aliasTarget.set(alias, deriveTargetRepo(alias, value, knownRepoNames));
      }
    }
  }

  // ── Pass 3: package names owned by a selected repo (its own package.json,
  // plus one level of `workspaces` glob expansion for a package monorepo). ──
  /** @type {Map<string, string>} package name -> owning repo name */
  const packageOwner = new Map();
  for (const repo of repos) {
    const pkgPath = join(repo.dir, 'package.json');
    const pkg = readJson(pkgPath);
    if (!pkg) continue;
    if (typeof pkg.name === 'string' && pkg.name.startsWith('@cloudbeds/')) {
      packageOwner.set(pkg.name, repo.name);
    }
    if (Array.isArray(pkg.workspaces)) {
      for (const pattern of pkg.workspaces) {
        const m = /^(.*)\/\*$/.exec(pattern);
        if (!m) continue;
        const baseDir = join(repo.dir, m[1]);
        if (!existsSync(baseDir)) continue;
        for (const entry of readdirSync(baseDir, { withFileTypes: true })) {
          if (!entry.isDirectory()) continue;
          const subPkg = readJson(join(baseDir, entry.name, 'package.json'));
          if (subPkg?.name?.startsWith?.('@cloudbeds/')) {
            packageOwner.set(subPkg.name, repo.name);
          }
        }
      }
    }
  }

  const written = [];

  // ── Node: roster (written into rosterTarget's own child dir — it covers
  // every repo, not one, so `covers:` names each repo's scope rather than a
  // child-relative file path) ──
  {
    const rows = repos
      .map((r) => {
        const oneliner = oneliners.get(r.name) ?? '';
        const base = baseBranches.get(r.name) ?? '?';
        return `| \`${r.name}\` | \`${r.relDir}/\` | ${base} | ${oneliner} |`;
      })
      .join('\n');
    const body = `${frontmatter({
      name: 'Selected-repo roster: every repo the graft graph currently indexes, its scope prefix, base branch, and what it does',
      slug: 'xrepo-roster',
      type: 'concept',
      covers: repos.map((r) => `${r.name}/`),
      generated_by: GENERATED_BY,
      generated_at: new Date().toISOString(),
    })}This lists every repo currently selected in \`.claude/selected-repos.txt\` and indexed
into the graft graph as its own scope. Use \`--in <scope>/\` on \`graft ask\`, \`graft grep\`,
or \`graft callers\` to narrow a query to one repo.

| Repo | Scope | Base branch | What it does |
|---|---|---|---|
${rows}

## Next command
- \`graft map\` for a directory-level overview across every scope above.
- \`graft ask "<topic>" --in <name>/\` to search inside one repo only.
- \`graft grep "<literal>" --in <name>/\` for every exact occurrence in one repo.
`;
    mkdirSync(rosterTarget.storeDir, { recursive: true });
    writeFileSync(join(rosterTarget.storeDir, 'xrepo-roster.md'), body);
    written.push(`${rosterTarget.name}/xrepo-roster.md`);
  }

  // ── Node: one per federation provider (a repo whose config exposes something) ──
  for (const repo of repos) {
    const fed = federationByRepo.get(repo.name);
    if (!fed || fed.exposes.length === 0) continue;

    const consumerAliases = [...aliasTarget.entries()]
      .filter(([, target]) => target === repo.name)
      .map(([alias]) => alias);

    const consumerCounts = {};
    for (const consumer of repos) {
      if (consumer.name === repo.name) continue;
      const srcDir = join(consumer.dir, 'src');
      let count = 0;
      for (const alias of consumerAliases) {
        count += countMatches(srcDir, aliasImportPatterns(alias));
      }
      if (count > 0) consumerCounts[consumer.name] = count;
    }
    const consumers = rankConsumers(consumerCounts);

    const exposedModules = fed.exposes.map((e) => e.key).join(', ') || '(none parsed)';
    const aliasList = consumerAliases.length > 0 ? consumerAliases.join(', ') : '(no alias seen elsewhere pointing here)';

    const exposesRows = fed.exposes
      .map((e) => `| \`${e.key}\` | \`${e.value}\` | ${e.line ?? '?'} |`)
      .join('\n');
    const remotesRows =
      fed.remotes
        .map((r) => {
          const target = aliasTarget.get(r.key) ?? deriveTargetRepo(r.key, r.value, knownRepoNames);
          const cloned = knownRepoNames.has(target) ? '' : ' (not cloned)';
          return `| \`${r.key}\` | \`${target}\`${cloned} | ${r.line ?? '?'} |`;
        })
        .join('\n') || '_none_';

    // Child-relative — this node lives inside repo.name's own child dir
    // (graft/children/<repo.name>/), so a covers pointer needs no repo prefix.
    const covers = [];
    if (fed.exposesRange) covers.push(`${fed.configFile}:L${fed.exposesRange[0]}-L${fed.exposesRange[1]}`);
    if (fed.remotesRange) covers.push(`${fed.configFile}:L${fed.remotesRange[0]}-L${fed.remotesRange[1]}`);
    if (covers.length === 0) covers.push(fed.configFile);

    // graft's CLI now runs with cwd=repos/ (./cb graft), so a file argument like
    // `skeleton` or `--in` is scoped by bare repo name, never a `repos/` prefix.
    const firstSourceExpose = fed.exposes.find((e) => e.value.startsWith('.'));
    const skeletonPath = firstSourceExpose ? join(repo.name, firstSourceExpose.value.replace(/^\.\//, '')) : null;

    const fallbackNote = fed.fallback
      ? `\n_Source: integration-map (fallback) — \`${fed.configFile}\` exists but this script's scan found nothing in it; values below come from \`.claude/integration-map/integration-data.json\` instead._\n`
      : '';

    const body = `${frontmatter({
      name: `Consumers of ${repo.name}: which repos consume its Module Federation modules (${exposedModules}) through the alias ${aliasList}, and what ${repo.name} exposes and depends on`,
      slug: `xrepo-federation-${repo.name}`,
      type: 'concept',
      covers,
      generated_by: GENERATED_BY,
      generated_at: new Date().toISOString(),
    })}\`${repo.name}\` is a Module Federation provider. It exposes ${fed.exposes.length} module(s)
(${exposedModules}) that other MFEs consume as \`${aliasList}/<Module>\`. Graft's own resolver
cannot see this edge (it only follows relative imports), so this node exists to make the
cross-repo consumer relationship discoverable by \`ask\`.
${fallbackNote}
### Exposes

| Module | Source | Line |
|---|---|---|
${exposesRows}

### Remotes (what ${repo.name} itself consumes)

| Alias | Target repo | Line |
|---|---|---|
${remotesRows}

### Consumers (import-line counts across the selected repos)

${consumersTable(consumers)}

## Next command
- \`graft grep "${aliasList.split(', ')[0] ?? repo.name}/${fed.exposes[0]?.key.replace(/^\.\//, '') ?? 'Module'}"\` for every literal import of one exposed module.
- \`graft ask "${repo.name} usage" --in ${consumers[0]?.repo ?? repo.name}/\` to see how the top consumer uses it.
${skeletonPath ? `- \`graft skeleton ${skeletonPath}\` for the exposed source file's whole API.` : ''}
`;
    mkdirSync(repo.storeDir, { recursive: true });
    writeFileSync(join(repo.storeDir, `xrepo-federation-${repo.name}.md`), body);
    written.push(`${repo.name}/xrepo-federation-${repo.name}.md`);
  }

  // ── Node: one per @cloudbeds/* package owned by a selected repo ──
  for (const [pkgName, ownerRepoName] of packageOwner.entries()) {
    const consumerCounts = {};
    for (const consumer of repos) {
      const srcDir = join(consumer.dir, 'src');
      const count = countMatches(srcDir, packageImportPatterns(pkgName));
      if (count > 0) consumerCounts[consumer.name] = count;
    }
    const consumers = rankConsumers(consumerCounts);
    const owner = repos.find((r) => r.name === ownerRepoName);
    const slug = `xrepo-package-${slugify(pkgName)}`;

    const body = `${frontmatter({
      name: `${pkgName}: owned by ${ownerRepoName} (the repo that publishes this package), consumed by which repos`,
      slug,
      type: 'concept',
      // Child-relative — written into owner's own child dir (graft/children/<ownerRepoName>/).
      covers: owner ? ['package.json'] : [],
      generated_by: GENERATED_BY,
      generated_at: new Date().toISOString(),
    })}\`${pkgName}\` is owned by \`${ownerRepoName}\` — that is the repo whose \`package.json\`
declares this package name, so it is where the package's source lives and where a change to it
should be made. Other repos consume it as a plain npm import (\`import ... from '${pkgName}'\`),
not through a Module Federation alias.

### Consumers (import-line counts across the selected repos)

${consumersTable(consumers)}

## Next command
- \`graft grep "${pkgName}"\` for every literal import of this package.
${consumers[0] ? `- \`graft ask "${pkgName} usage" --in ${consumers[0].repo}/\` to see how the top consumer uses it.` : ''}
- \`graft ask "${pkgName}" --in ${ownerRepoName}/\` to look at the package's own source.
`;
    if (owner) {
      mkdirSync(owner.storeDir, { recursive: true });
      writeFileSync(join(owner.storeDir, `${slug}.md`), body);
      written.push(`${ownerRepoName}/${slug}.md`);
    }
  }

  // ── Node: pointer to the LLM-generated integration map and API route map
  // (written into rosterTarget's own child dir; `covers` here names files
  // under the ai-workspace root itself, not repo.name's tree, since this
  // node's sources live outside repos/ entirely — there is no child-relative
  // form for them) ──
  {
    const generatedAt = integrationMap?.generatedAt ?? 'unknown';
    const apiRouteMapPath = join(WORKSPACE, 'docs', 'reference', 'api-route-map.md');
    const apiRouteMapNote = existsSync(apiRouteMapPath)
      ? `\`docs/reference/api-route-map.md\` (present)`
      : `\`docs/reference/api-route-map.md\` (not generated yet — run \`./cb regenerate-api-routes\`)`;

    const body = `${frontmatter({
      name: 'Pointer to the integration map and API route map — for ports, Docker routing, API URL constants, and PHP route ownership that the code graph does not cover',
      slug: 'xrepo-integration-map',
      type: 'concept',
      covers: [
        '.claude/integration-map/README.md',
        '.claude/integration-map/npm-dependencies.md',
        '.claude/integration-map/module-federation.md',
        '.claude/integration-map/docker-services.md',
        '.claude/integration-map/api-services.md',
        '.claude/integration-map/repo-interactions.md',
        '.claude/integration-map/integration-data.json',
        'docs/reference/api-route-map.md',
      ],
      generated_by: GENERATED_BY,
      generated_at: new Date().toISOString(),
    })}The bridge nodes in this graph (\`xrepo-federation-*\`, \`xrepo-package-*\`) cover Module
Federation exposes/remotes and npm package ownership only. Questions about ports, Docker/Traefik
routing, API URL constants per environment, or which PHP route lives in which file are answered
by the separately generated integration map instead, last generated ${generatedAt}:

- \`.claude/integration-map/README.md\` — architecture overview, topology diagram, per-repo quick reference
- \`.claude/integration-map/npm-dependencies.md\` — package-to-source-repo mapping, monorepo workspaces
- \`.claude/integration-map/module-federation.md\` — federation topology, exposed/consumed modules
- \`.claude/integration-map/docker-services.md\` — ports, Traefik routing, network architecture
- \`.claude/integration-map/api-services.md\` — API URL constants, domain resolution per environment
- \`.claude/integration-map/repo-interactions.md\` — federation import heatmap, cross-MFE patterns
- ${apiRouteMapNote} — every API route mapped to its source repo/file

## Next command
- Read the specific integration-map file above for the question at hand — this node is a pointer, not a substitute.
- \`./cb regenerate-context --graft\` to refresh both the integration map and these bridge nodes together.
`;
    mkdirSync(rosterTarget.storeDir, { recursive: true });
    writeFileSync(join(rosterTarget.storeDir, 'xrepo-integration-map.md'), body);
    written.push(`${rosterTarget.name}/xrepo-integration-map.md`);
  }

  console.log(`bridge nodes: ${written.length} written`);
}

main();
