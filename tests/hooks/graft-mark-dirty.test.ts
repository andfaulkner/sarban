import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync, readFileSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const SCRIPT = path.join(REPO_ROOT, '.claude', 'helpers', 'graft-mark-dirty.cjs');

/**
 * Builds a throwaway project dir with a stub `@nanonets/graft` package —
 * just enough of `dist/claude/hooks.js` (existence only, so graft-resolve's
 * `entry()` picks this package) and `dist/util/state.js` (a real `patchStats`
 * implementation) for `graft-mark-dirty.cjs` to resolve and call against,
 * without touching the real workspace's graft graph or npm's global install.
 */
function createFixture(): string {
  const dir = mkdtempSync(path.join(tmpdir(), 'graft-mark-dirty-'));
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
    function statsPath(d) { return join(d, 'graft', '.cache', 'stats.json'); }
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
  return path.join(dir, 'graft', '.cache', 'stats.json');
}

function nodesDirtyPath(dir: string): string {
  return path.join(dir, 'graft', '.cache', 'aiw-nodes-dirty');
}

function runHook(dir: string, stdin: string): { code: number } {
  try {
    execFileSync('node', [SCRIPT], { cwd: dir, env: { ...process.env, CLAUDE_PROJECT_DIR: dir }, input: stdin, stdio: ['pipe', 'ignore', 'ignore'] });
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

  it('exits 0 on malformed stdin', () => {
    const result = runHook(dir, 'not json');
    expect(result.code).toBe(0);
    expect(existsSync(statsPath(dir))).toBe(false);
  });
});
