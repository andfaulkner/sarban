import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync, readFileSync, existsSync, copyFileSync, realpathSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const SCRIPT_SRC = path.join(REPO_ROOT, '.claude', 'helpers', 'graft-mark-dirty.cjs');
const RESOLVE_SRC = path.join(REPO_ROOT, '.claude', 'helpers', 'graft-resolve.cjs');

/**
 * Builds a throwaway ai-workspace-shaped fixture: `<fixture>/.claude/helpers/`
 * holds a copy of the real shim (plus graft-resolve.cjs, which it requires),
 * `<fixture>/repos/` stands in for the child repos dir, and a stub
 * `@nanonets/graft` package sits at `<fixture>/node_modules/` — just enough of
 * `dist/claude/hooks.js` (existence only, so graft-resolve's `entry()` picks
 * this package) and `dist/util/state.js` (a real `patchStats` implementation)
 * for the shim to resolve and call against.
 *
 * graft-mark-dirty.cjs computes the workspace root from its own file location
 * (`path.resolve(__dirname, '..', '..')`), not from an env var, so the fixture
 * must physically mirror the real `.claude/helpers/` layout for that
 * computation to land on the fixture root — copying the script in is what
 * makes that possible.
 */
function createFixture(): string {
  // realpath immediately — on macOS $TMPDIR resolves through a /tmp -> /private/tmp
  // symlink, and the shim computes its workspace root via __dirname (which node
  // resolves through realpath), so an unresolved fixture path would make an
  // absolute-file_path test's path.relative(WS, absPath) start with ".." even
  // though both name the same directory (see tests/graft-index/unit.test.ts's
  // "run" describe block for the same quirk, hit first in Step 13).
  const dir = realpathSync(mkdtempSync(path.join(tmpdir(), 'graft-mark-dirty-')));
  const helpersDir = path.join(dir, '.claude', 'helpers');
  mkdirSync(helpersDir, { recursive: true });
  mkdirSync(path.join(dir, 'repos'), { recursive: true });
  copyFileSync(SCRIPT_SRC, path.join(helpersDir, 'graft-mark-dirty.cjs'));
  copyFileSync(RESOLVE_SRC, path.join(helpersDir, 'graft-resolve.cjs'));

  const pkgDir = path.join(dir, 'node_modules', '@nanonets', 'graft');
  mkdirSync(path.join(pkgDir, 'dist', 'claude'), { recursive: true });
  mkdirSync(path.join(pkgDir, 'dist', 'util'), { recursive: true });
  writeFileSync(path.join(pkgDir, 'package.json'), JSON.stringify({ name: '@nanonets/graft', version: '0.18.0', type: 'module' }));
  writeFileSync(path.join(pkgDir, 'dist', 'claude', 'hooks.js'), 'export async function main() {}\n');
  writeFileSync(
    path.join(pkgDir, 'dist', 'util', 'state.js'),
    `
    import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
    import { join, dirname } from 'node:path';
    function statsPath(d) { return join(process.env.GRAFT_DIR, '.cache', 'stats.json'); }
    function readJson(p) { try { return JSON.parse(readFileSync(p, 'utf8')); } catch { return null; } }
    export function readStats(d) { return readJson(statsPath(d)); }
    export function patchStats(d, patch) {
      const next = { ...(readStats(d) ?? {}), ...patch };
      mkdirSync(dirname(statsPath(d)), { recursive: true });
      writeFileSync(statsPath(d), JSON.stringify(next));
      return next;
    }
    `,
  );
  return dir;
}

function statsPath(dir: string): string {
  return path.join(dir, 'graft', 'children', '_workspace', '.cache', 'stats.json');
}

function nodesDirtyPath(dir: string): string {
  return path.join(dir, 'graft', 'children', '_workspace', '.cache', 'aiw-nodes-dirty');
}

function runHook(dir: string, stdin: string): { code: number } {
  const script = path.join(dir, '.claude', 'helpers', 'graft-mark-dirty.cjs');
  try {
    execFileSync('node', [script], { cwd: dir, env: process.env, input: stdin, stdio: ['pipe', 'ignore', 'ignore'] });
    return { code: 0 };
  } catch (err) {
    const e = err as { status: number | null };
    return { code: e.status ?? -1 };
  }
}

describe('graft-mark-dirty.cjs', () => {
  let dir: string;

  beforeEach(() => { dir = createFixture(); });
  afterEach(() => rmSync(dir, { recursive: true, force: true }));

  it('sets dirty and lastFile for an edited source file', () => {
    const result = runHook(dir, JSON.stringify({ tool_input: { file_path: 'src/foo.ts' } }));
    expect(result.code).toBe(0);
    const stats = JSON.parse(readFileSync(statsPath(dir), 'utf8'));
    expect(stats.dirty).toBe(true);
    expect(stats.lastFile).toBe('foo.ts');
    expect(existsSync(nodesDirtyPath(dir))).toBe(false);
  });

  it('sets the nodes-dirty flag for a webpack.config.ts edit', () => {
    const result = runHook(dir, JSON.stringify({ tool_input: { file_path: 'webpack.config.ts' } }));
    expect(result.code).toBe(0);
    expect(existsSync(nodesDirtyPath(dir))).toBe(true);
  });

  it('does not set the nodes-dirty flag for an ordinary source file', () => {
    const result = runHook(dir, JSON.stringify({ tool_input: { file_path: 'src/foo.ts' } }));
    expect(result.code).toBe(0);
    expect(existsSync(nodesDirtyPath(dir))).toBe(false);
  });

  it('ignores a file under graft/', () => {
    const result = runHook(dir, JSON.stringify({ tool_input: { file_path: 'graft/xrepo-roster.md' } }));
    expect(result.code).toBe(0);
    expect(existsSync(statsPath(dir))).toBe(false);
  });

  it('handles an absolute file path resolved against the workspace root', () => {
    const result = runHook(dir, JSON.stringify({ tool_input: { file_path: path.join(dir, 'repos', 'mfd-common', 'src', 'foo.ts') } }));
    expect(result.code).toBe(0);
    const stats = JSON.parse(readFileSync(statsPath(dir), 'utf8'));
    expect(stats.dirty).toBe(true);
    expect(stats.lastFile).toBe('foo.ts');
  });

  it('exits 0 on malformed stdin', () => {
    const result = runHook(dir, 'not json');
    expect(result.code).toBe(0);
    expect(existsSync(statsPath(dir))).toBe(false);
  });
});
