import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync, readFileSync, existsSync, copyFileSync, realpathSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const SCRIPT_SRC = path.join(REPO_ROOT, '.claude', 'helpers', 'graft-hooks.cjs');
const RESOLVE_SRC = path.join(REPO_ROOT, '.claude', 'helpers', 'graft-resolve.cjs');

/**
 * Builds a throwaway ai-workspace-shaped fixture: `<fixture>/.claude/helpers/`
 * holds a copy of the real shim, `<fixture>/repos/` stands in for the child
 * repos dir, and a stub `@nanonets/graft` package (version above the real
 * installed one, so graft-hooks.cjs's own `entry()`/`best()` resolution picks
 * this stub over the real, baked-in absolute path) sits at
 * `<fixture>/node_modules/`.
 *
 * graft-hooks.cjs computes the workspace root from its own file location
 * (`path.resolve(__dirname, '..', '..')`), not from an env var, so the
 * fixture must physically mirror the real `.claude/helpers/` layout —
 * copying the script in is what makes that possible. realpath immediately:
 * macOS's $TMPDIR resolves through a /tmp -> /private/tmp symlink, and
 * __dirname resolves through realpath too, so an unresolved fixture path
 * would desync WS's absolute value from this test's own path.join()s.
 */
function createFixture(): string {
  const dir = realpathSync(mkdtempSync(path.join(tmpdir(), 'graft-grep-nudge-')));
  const helpersDir = path.join(dir, '.claude', 'helpers');
  mkdirSync(helpersDir, { recursive: true });
  mkdirSync(path.join(dir, 'repos'), { recursive: true });
  copyFileSync(SCRIPT_SRC, path.join(helpersDir, 'graft-hooks.cjs'));
  copyFileSync(RESOLVE_SRC, path.join(helpersDir, 'graft-resolve.cjs'));

  const pkgDir = path.join(dir, 'node_modules', '@nanonets', 'graft');
  mkdirSync(path.join(pkgDir, 'dist', 'claude'), { recursive: true });
  writeFileSync(path.join(pkgDir, 'package.json'), JSON.stringify({ name: '@nanonets/graft', version: '99.0.0', type: 'module' }));
  writeFileSync(path.join(pkgDir, 'dist', 'claude', 'hooks.js'), 'export async function main() {}\n');
  return dir;
}

function writeOnlyDirs(dir: string, lines: string[]): void {
  const p = path.join(dir, 'graft', 'children', '_workspace', '.cache', 'aiw-only-dirs.txt');
  mkdirSync(path.dirname(p), { recursive: true });
  writeFileSync(p, `${lines.join('\n')}\n`);
}

function nudgeFilePath(dir: string, sessionId: string): string {
  return path.join(dir, 'graft', 'children', '_workspace', '.cache', 'session', `${sessionId}.nudge`);
}

function runToolSavings(dir: string, input: Record<string, unknown>): string {
  const script = path.join(dir, '.claude', 'helpers', 'graft-hooks.cjs');
  return execFileSync('node', [script, 'tool-savings'], {
    cwd: dir,
    env: process.env,
    input: JSON.stringify(input),
    encoding: 'utf8',
  });
}

describe('graft-hooks.cjs: grep-under-indexed-path nudge', () => {
  let dir: string;

  beforeEach(() => {
    dir = createFixture();
    writeOnlyDirs(dir, ['repos/mfd-common', 'scripts']);
  });
  afterEach(() => rmSync(dir, { recursive: true, force: true }));

  it('emits a PostToolUse nudge on the first Grep under an indexed path', () => {
    const stdout = runToolSavings(dir, {
      tool_name: 'Grep',
      tool_input: { pattern: 'foo', path: 'repos/mfd-common' },
      session_id: 'sess-1',
    });
    const parsed = JSON.parse(stdout);
    expect(parsed.hookSpecificOutput.hookEventName).toBe('PostToolUse');
    expect(parsed.hookSpecificOutput.additionalContext).toContain('repos/mfd-common');
    expect(parsed.hookSpecificOutput.additionalContext).toContain('graft_find_all');
    expect(readFileSync(nudgeFilePath(dir, 'sess-1'), 'utf8')).toContain('Grep');
  });

  it('stays silent on a second Grep in the same session', () => {
    runToolSavings(dir, { tool_name: 'Grep', tool_input: { pattern: 'foo', path: 'repos/mfd-common' }, session_id: 'sess-2' });
    const stdout = runToolSavings(dir, { tool_name: 'Grep', tool_input: { pattern: 'bar', path: 'repos/mfd-common' }, session_id: 'sess-2' });
    expect(stdout.trim()).toBe('');
  });

  it('stays silent for a path outside the indexed list', () => {
    const stdout = runToolSavings(dir, {
      tool_name: 'Grep',
      tool_input: { pattern: 'foo', path: 'docs' },
      session_id: 'sess-3',
    });
    expect(stdout.trim()).toBe('');
    expect(existsSync(nudgeFilePath(dir, 'sess-3'))).toBe(false);
  });

  it('stays silent for a tool other than Grep/Glob', () => {
    const stdout = runToolSavings(dir, {
      tool_name: 'Read',
      tool_input: { file_path: 'repos/mfd-common/src/index.ts' },
      session_id: 'sess-4',
    });
    expect(stdout.trim()).toBe('');
  });

  it('resolves an absolute tool_input.path against the workspace root', () => {
    const stdout = runToolSavings(dir, {
      tool_name: 'Grep',
      tool_input: { pattern: 'foo', path: path.join(dir, 'repos', 'mfd-common', 'src') },
      session_id: 'sess-5',
    });
    const parsed = JSON.parse(stdout);
    expect(parsed.hookSpecificOutput.additionalContext).toContain('repos/mfd-common');
  });
});
