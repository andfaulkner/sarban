// Shared resolver for the graft shims in this directory (graft-hooks.cjs, graft-statusline.cjs).
// Locates the installed @nanonets/graft package's dist/claude dir so the shims can import the
// real hook / statusline code from it — the logic lives in the package and upgrades with it.
//
// Adapted from the shim `graft init` generates: the original bakes in the absolute path graft
// was running from at init time, which only resolves on the machine that ran init. Here that
// is replaced by a scan of the npm cache's _npx dir, so anyone running graft via
// `npx @nanonets/graft` is found on their own machine.
//
// Candidates, cheapest first (no subprocess for 1–3):
//   1. repo node_modules   — a local dev-dep install.
//   2. execDir/../lib      — the classic prefix layout (covers nvm).
//   3. npm cache _npx/*    — every `npx @nanonets/graft` install on this machine.
//   4. `npm root -g`       — authoritative global dir; only shelled out to when 1–3 all miss.
//
// Among the candidates that exist we take the HIGHEST VERSION, not the first hit, so an
// upgrade in any one location wins over a stale copy elsewhere.
const path = require('path');
const fs = require('fs');
const os = require('os');
const { execFileSync } = require('child_process');
const dir = process.env.CLAUDE_PROJECT_DIR || process.cwd();
const PKG_DIST = path.join('node_modules', '@nanonets', 'graft', 'dist', 'claude');

// The dist/claude dir of @nanonets/graft resolved from a base whose node_modules is searched.
function fromPkg(base) {
  try {
    const pkg = require.resolve('@nanonets/graft/package.json', { paths: [base] });
    return path.join(path.dirname(pkg), 'dist', 'claude');
  } catch { return null; }
}

// npm's cache dir: explicit config override first, else the platform default.
function npmCacheDir() {
  if (process.env.npm_config_cache) return process.env.npm_config_cache;
  if (process.platform === 'win32' && process.env.LOCALAPPDATA) return path.join(process.env.LOCALAPPDATA, 'npm-cache');
  return path.join(os.homedir(), '.npm');
}

// Every graft dist/claude dir in the npx cache (one per `npx @nanonets/graft` install hash).
function fromNpxCache() {
  const npx = path.join(npmCacheDir(), '_npx');
  let hashes;
  try { hashes = fs.readdirSync(npx); } catch { return []; }
  return hashes.map((h) => path.join(npx, h, PKG_DIST)).filter((d) => fs.existsSync(d));
}

// The global node_modules dir per npm (handles Homebrew/Windows/volta). Queried on demand.
function globalRoot() {
  try {
    const root = execFileSync('npm', ['root', '-g'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], shell: process.platform === 'win32' }).trim();
    return root || null;
  } catch { return null; /* npm unavailable */ }
}

// The version of the package a dist/claude dir belongs to, or null if unreadable.
function versionOf(distClaude) {
  try {
    return JSON.parse(fs.readFileSync(path.join(distClaude, '..', '..', 'package.json'), 'utf8')).version || null;
  } catch { return null; }
}

// Numeric-dotted compare of the release part; an unreadable version loses to any known one.
function newer(a, b) {
  if (!a) return false;
  if (!b) return true;
  const p = (v) => String(v).split('-')[0].split('.').map((n) => Number(n) || 0);
  const pa = p(a), pb = p(b);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0);
    if (d !== 0) return d > 0;
  }
  return false;
}

// The highest-versioned dir in `dirs` that actually contains `name`, or null.
function best(dirs, name) {
  let bestDir = null, bestVer = null;
  for (const d of dirs) {
    if (!d || !fs.existsSync(path.join(d, name))) continue;
    const v = versionOf(d);
    if (bestDir === null || newer(v, bestVer)) { bestDir = d; bestVer = v; }
  }
  return bestDir;
}

// Absolute path to `name` (e.g. "hooks.js") inside the best available graft dist/claude dir.
function entry(name) {
  // Cheap candidates first, and only shell out to npm when every one of them misses.
  const cheap = [fromPkg(dir), fromPkg(path.join(path.dirname(process.execPath), '..', 'lib')), ...fromNpxCache()];
  const hit = best(cheap, name);
  if (hit) return path.join(hit, name);
  const gr = globalRoot();
  const global = gr && path.join(gr, '@nanonets', 'graft', 'dist', 'claude');
  if (global && fs.existsSync(path.join(global, name))) return path.join(global, name);
  return path.join(dir, 'dist', 'claude', name); // last-ditch; import will no-op if absent
}

module.exports = { entry };
