import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync, readFileSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const SCRIPT = path.join(REPO_ROOT, '.claude', 'helpers', 'graft-hooks.cjs');

/**
 * Builds a throwaway project dir with a stub `@nanonets/graft` package whose
 * `dist/claude/hooks.js` exports a no-op `main`. Version is set above the real
 * installed package so `graft-hooks.cjs`'s own `entry()`/`best()` resolution
 * (which picks the highest-versioned candidate that has the file) picks this
 * stub over the real, baked-in absolute path, without needing to touch the
 * real workspace's graft graph.
 */
function createFixture(): string {
  const dir = mkdtempSync(path.join(tmpdir(), 'graft-grep-nudge-'));
  const pkgDir = path.join(dir, 'node_modules', '@nanonets', 'graft');
  mkdirSync(path.join(pkgDir, 'dist', 'claude'), { recursive: true });
  writeFileSync(path.join(pkgDir, 'package.json'), JSON.stringify({ name: '@nanonets/graft', version: '99.0.0', type: 'module' }));
  writeFileSync(path.join(pkgDir, 'dist', 'claude', 'hooks.js'), 'export async function main() {}\n');
  return dir;
}

function writeOnlyDirs(dir: string, lines: string[]): void {
  const p = path.join(dir, 'graft', '.cache', 'aiw-only-dirs.txt');
  mkdirSync(path.dirname(p), { recursive: true });
  writeFileSync(p, `${lines.join('\n')}\n`);
}

function nudgeFilePath(dir: string, sessionId: string): string {
  return path.join(dir, 'graft', '.cache', 'session', `${sessionId}.nudge`);
}

function runToolSavings(dir: string, input: Record<string, unknown>): string {
  return execFileSync('node', [SCRIPT, 'tool-savings'], {
    cwd: dir,
    env: { ...process.env, CLAUDE_PROJECT_DIR: dir },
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
});
