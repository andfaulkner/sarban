import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const PRE_COMMIT_GUARD = path.join(REPO_ROOT, 'scripts', 'hooks', 'pre-commit-guard.sh');
const BASH_GUARDRAILS = path.join(REPO_ROOT, 'scripts', 'hooks', 'bash-guardrails.sh');

/**
 * Run a hook script the way Claude Code's PreToolUse invokes it: JSON payload
 * on stdin, cwd set by the caller. Returns { code, stdout, stderr }.
 */
function runHook(
  script: string,
  command: string,
  cwd: string,
): { code: number; stdout: string; stderr: string } {
  const payload = JSON.stringify({ tool_input: { command } });
  try {
    const stdout = execFileSync('bash', [script], {
      input: payload,
      encoding: 'utf-8',
      cwd,
    });
    return { code: 0, stdout, stderr: '' };
  } catch (err) {
    const e = err as { status: number; stdout: string; stderr: string };
    return { code: e.status, stdout: e.stdout ?? '', stderr: e.stderr ?? '' };
  }
}

function git(cwd: string, ...args: string[]): void {
  execFileSync('git', args, { cwd, stdio: 'ignore' });
}

describe('pre-commit-guard.sh: gitlink detection', () => {
  let tmp: string;

  beforeAll(() => {
    tmp = mkdtempSync(path.join(tmpdir(), 'pre-commit-guard-'));
    git(tmp, 'init', '-q');
    git(tmp, 'config', 'user.email', 'a@b.com');
    git(tmp, 'config', 'user.name', 'a');

    // A nested repo clone, staged as a gitlink (mode 160000).
    const nested = path.join(tmp, 'repos', 'child-repo');
    mkdirSync(nested, { recursive: true });
    git(nested, 'init', '-q');
    git(nested, 'config', 'user.email', 'a@b.com');
    git(nested, 'config', 'user.name', 'a');
    git(nested, 'commit', '-q', '--allow-empty', '-m', 'init');

    // A normal staged file.
    writeFileSync(path.join(tmp, 'scripts'), 'placeholder');
  });

  afterAll(() => rmSync(tmp, { recursive: true, force: true }));

  it('blocks a git commit when a gitlink is staged', () => {
    execFileSync('git', ['add', 'repos/child-repo'], { cwd: tmp, stdio: 'ignore' });
    const result = runHook(PRE_COMMIT_GUARD, 'git commit -m "add nested repo"', tmp);
    expect(result.code).toBe(2);
    expect(result.stderr).toMatch(/gitlink/i);
    expect(result.stderr).toMatch(/repos\/child-repo/);
    expect(result.stderr).toMatch(/git rm --cached/);
    execFileSync('git', ['reset'], { cwd: tmp, stdio: 'ignore' });
  });

  it('allows a git commit when only a normal file is staged', () => {
    execFileSync('git', ['add', 'scripts'], { cwd: tmp, stdio: 'ignore' });
    const result = runHook(PRE_COMMIT_GUARD, 'git commit -m "normal file"', tmp);
    expect(result.code).toBe(0);
    execFileSync('git', ['reset'], { cwd: tmp, stdio: 'ignore' });
  });
});

describe('bash-guardrails.sh: direct graft invocations', () => {
  const tmp = REPO_ROOT; // cwd is irrelevant to this guard; it only inspects the command string

  const blocked = [
    'npx graft ask x',
    'graft build',
  ];
  const allowed = [
    './cb graft ask x',
    'scripts/graft-index.sh build',
    'node scripts/graft/mcp-smoke.mjs',
  ];

  it.each(blocked)('blocks "%s"', (cmd) => {
    const result = runHook(BASH_GUARDRAILS, cmd, tmp);
    expect(result.code).toBe(2);
    expect(result.stderr).toMatch(/Blocked by guardrail/);
    expect(result.stderr).toMatch(/\.\/cb graft/);
  });

  it.each(allowed)('allows "%s"', (cmd) => {
    const result = runHook(BASH_GUARDRAILS, cmd, tmp);
    expect(result.code).toBe(0);
  });
});
