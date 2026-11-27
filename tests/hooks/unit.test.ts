import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const PRE_COMMIT_GUARD = path.join(REPO_ROOT, 'scripts', 'hooks', 'pre-commit-guard.sh');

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

const AUTO_COMMIT_CHECK = path.join(REPO_ROOT, 'scripts', 'hooks', 'auto-commit-check.sh');

type StopResult = { code: number; stdout: string; decision?: string; reason: string };

/**
 * Run auto-commit-check.sh the way Claude Code's Stop event invokes it.
 * CLAUDE_JOB_DIR and SB_AUTO_COMMIT are dropped from the inherited
 * environment (this suite may itself run inside a background job) and set
 * only through `env`.
 */
function runStopHook(
  payload: Record<string, unknown>,
  cwd: string,
  env: Record<string, string> = {},
): StopResult {
  const base = { ...process.env };
  delete base.CLAUDE_JOB_DIR;
  delete base.SB_AUTO_COMMIT;
  let code = 0;
  let stdout = '';
  try {
    stdout = execFileSync('bash', [AUTO_COMMIT_CHECK], {
      input: JSON.stringify(payload),
      encoding: 'utf-8',
      cwd,
      env: { ...base, ...env },
    });
  } catch (err) {
    const e = err as { status: number; stdout: string };
    code = e.status;
    stdout = e.stdout ?? '';
  }
  const parsed = stdout.trim() ? JSON.parse(stdout) : {};
  return { code, stdout, decision: parsed.decision, reason: parsed.reason ?? '' };
}

/** One assistant transcript entry holding a single tool call. */
function toolCall(
  name: string,
  input: Record<string, unknown>,
  opts: { at?: Date; bg?: boolean } = {},
): string {
  return JSON.stringify({
    type: 'assistant',
    timestamp: (opts.at ?? new Date()).toISOString(),
    ...(opts.bg === false ? {} : { sessionKind: 'bg' }),
    message: { role: 'assistant', content: [{ type: 'tool_use', name, input }] },
  });
}

describe('auto-commit-check.sh: background jobs commit their own edits', () => {
  let tmp: string;
  let repo: string;
  let n = 0;

  /** Seconds from now, as a Date: edits "after" a commit made in the test. */
  const later = (secs = 60) => new Date(Date.now() + secs * 1000);

  function writeTranscript(lines: string[], name = `t${++n}`): string {
    const file = path.join(tmp, 'transcripts', `${name}.jsonl`);
    mkdirSync(path.dirname(file), { recursive: true });
    writeFileSync(file, lines.join('\n') + '\n');
    return file;
  }

  function commitAll(cwd: string, msg: string): void {
    git(cwd, 'add', '-A');
    git(cwd, 'commit', '-q', '-m', msg);
  }

  function initRepo(dir: string): void {
    mkdirSync(dir, { recursive: true });
    git(dir, 'init', '-q');
    git(dir, 'config', 'user.email', 'a@b.com');
    git(dir, 'config', 'user.name', 'a');
    git(dir, 'config', 'commit.gpgsign', 'false');
  }

  /** Put the repo back to a clean tree between tests. */
  function clean(): void {
    git(repo, 'checkout', '-q', '--', '.');
    git(repo, 'clean', '-fdq');
  }

  beforeAll(() => {
    tmp = mkdtempSync(path.join(tmpdir(), 'auto-commit-check-'));
    repo = path.join(tmp, 'ws');
    initRepo(repo);
    mkdirSync(path.join(repo, 'scripts'));
    writeFileSync(path.join(repo, 'scripts', 'mine.sh'), 'echo one\n');
    writeFileSync(path.join(repo, 'scripts', 'theirs.sh'), 'echo one\n');
    writeFileSync(path.join(repo, '.gitignore'), 'tmp/\nrepos/\n');
    commitAll(repo, 'init');
  });

  afterAll(() => rmSync(tmp, { recursive: true, force: true }));

  it('blocks when a file the job edited is still uncommitted', () => {
    const mine = path.join(repo, 'scripts', 'mine.sh');
    writeFileSync(mine, 'echo two\n');
    const transcript = writeTranscript([
      toolCall('Edit', { file_path: mine }, { at: later() }),
    ]);
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo);
    expect(result.code).toBe(0);
    expect(result.decision).toBe('block');
    expect(result.reason).toMatch(/1 file\(s\)/);
    expect(result.reason).toMatch(/^ {2}.M scripts\/mine\.sh$/m);
    expect(result.reason).toMatch(/add -- 'scripts\/mine\.sh'/);
    // The commit names its files too: the index is shared between jobs.
    expect(result.reason).toMatch(/commit -m '[^']+' -- 'scripts\/mine\.sh'/);
    expect(result.reason).toMatch(/Do not push/);
    clean();
  });

  it('blocks for a new file the job wrote', () => {
    const fresh = path.join(repo, 'docs', 'new.md');
    mkdirSync(path.dirname(fresh), { recursive: true });
    writeFileSync(fresh, '# new\n');
    const transcript = writeTranscript([toolCall('Write', { file_path: fresh })]);
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo);
    expect(result.decision).toBe('block');
    expect(result.reason).toMatch(/\?\? docs\/new\.md/);
    clean();
  });

  it('resolves a relative path against the payload cwd', () => {
    writeFileSync(path.join(repo, 'scripts', 'mine.sh'), 'echo rel\n');
    const transcript = writeTranscript([
      toolCall('Edit', { file_path: 'scripts/mine.sh' }, { at: later() }),
    ]);
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, tmp);
    expect(result.decision).toBe('block');
    expect(result.reason).toMatch(/scripts\/mine\.sh/);
    clean();
  });

  it('passes when the edits were committed', () => {
    const mine = path.join(repo, 'scripts', 'mine.sh');
    writeFileSync(mine, 'echo committed\n');
    const transcript = writeTranscript([toolCall('Edit', { file_path: mine })]);
    commitAll(repo, 'edit mine');
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo);
    expect(result.code).toBe(0);
    expect(result.stdout.trim()).toBe('');
  });

  it("leaves another job's uncommitted files alone", () => {
    const mine = path.join(repo, 'scripts', 'mine.sh');
    writeFileSync(mine, 'echo mine again\n');
    const transcript = writeTranscript([
      toolCall('Edit', { file_path: mine }, { at: later() }),
    ]);
    writeFileSync(path.join(repo, 'scripts', 'theirs.sh'), 'echo theirs\n');
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo);
    expect(result.decision).toBe('block');
    expect(result.reason).toMatch(/1 file\(s\)/);
    expect(result.reason).not.toMatch(/theirs\.sh/);
    clean();
  });

  it('passes when a commit touched the file after the job last edited it', () => {
    // The job's edit went in with that commit; what is dirty now is a later
    // change by someone else.
    const mine = path.join(repo, 'scripts', 'mine.sh');
    const transcript = writeTranscript([
      toolCall('Edit', { file_path: mine }, { at: new Date(Date.now() - 3600_000) }),
    ]);
    writeFileSync(mine, 'echo job edit\n');
    commitAll(repo, 'job edit');
    writeFileSync(mine, 'echo other job\n');
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo);
    expect(result.stdout.trim()).toBe('');
    clean();
  });

  it('ignores gitignored files', () => {
    const scratch = path.join(repo, 'tmp', 'notes.md');
    mkdirSync(path.dirname(scratch), { recursive: true });
    writeFileSync(scratch, 'scratch\n');
    const transcript = writeTranscript([toolCall('Write', { file_path: scratch })]);
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo);
    expect(result.stdout.trim()).toBe('');
    clean();
  });

  it('ignores files outside any git repo and paths whose directory is gone', () => {
    const outside = mkdtempSync(path.join(tmpdir(), 'auto-commit-outside-'));
    try {
      const loose = path.join(outside, 'loose.txt');
      writeFileSync(loose, 'x\n');
      const transcript = writeTranscript([
        toolCall('Write', { file_path: loose }),
        toolCall('Write', { file_path: path.join(repo, 'gone', 'x.md') }),
      ]);
      const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo);
      expect(result.stdout.trim()).toBe('');
    } finally {
      rmSync(outside, { recursive: true, force: true });
    }
  });

  it('does nothing for a session that is not a background job', () => {
    const mine = path.join(repo, 'scripts', 'mine.sh');
    writeFileSync(mine, 'echo interactive\n');
    const transcript = writeTranscript([
      toolCall('Edit', { file_path: mine }, { at: later(), bg: false }),
    ]);
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo);
    expect(result.stdout.trim()).toBe('');
    clean();
  });

  it('treats CLAUDE_JOB_DIR as a background job even without sessionKind', () => {
    const mine = path.join(repo, 'scripts', 'mine.sh');
    writeFileSync(mine, 'echo job dir\n');
    const transcript = writeTranscript([
      toolCall('Edit', { file_path: mine }, { at: later(), bg: false }),
    ]);
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo, {
      CLAUDE_JOB_DIR: path.join(tmp, 'jobs', 'abcd1234'),
    });
    expect(result.decision).toBe('block');
    clean();
  });

  it('waits while the job has background tasks in flight', () => {
    const mine = path.join(repo, 'scripts', 'mine.sh');
    writeFileSync(mine, 'echo waiting\n');
    const transcript = writeTranscript([
      toolCall('Edit', { file_path: mine }, { at: later() }),
    ]);
    const jobDir = path.join(tmp, 'jobs', 'inflight');
    mkdirSync(jobDir, { recursive: true });
    const stateFile = path.join(jobDir, 'state.json');
    const run = () =>
      runStopHook({ transcript_path: transcript, cwd: repo }, repo, { CLAUDE_JOB_DIR: jobDir });

    writeFileSync(stateFile, JSON.stringify({ inFlight: { tasks: 1, kinds: ['local_agent'] } }));
    expect(run().stdout.trim()).toBe('');

    writeFileSync(stateFile, JSON.stringify({ inFlight: { tasks: 0, kinds: [] } }));
    expect(run().decision).toBe('block');

    writeFileSync(stateFile, '{ not json');
    expect(run().decision).toBe('block');
    clean();
  });

  it('asks only once: passes when the stop already follows a Stop-hook block', () => {
    const mine = path.join(repo, 'scripts', 'mine.sh');
    writeFileSync(mine, 'echo again\n');
    const transcript = writeTranscript([
      toolCall('Edit', { file_path: mine }, { at: later() }),
    ]);
    const result = runStopHook(
      { transcript_path: transcript, cwd: repo, stop_hook_active: true },
      repo,
    );
    expect(result.stdout.trim()).toBe('');
    clean();
  });

  it('is turned off by SB_AUTO_COMMIT=0', () => {
    const mine = path.join(repo, 'scripts', 'mine.sh');
    writeFileSync(mine, 'echo off\n');
    const transcript = writeTranscript([
      toolCall('Edit', { file_path: mine }, { at: later() }),
    ]);
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo, {
      SB_AUTO_COMMIT: '0',
    });
    expect(result.stdout.trim()).toBe('');
    clean();
  });

  it('counts edits made by subagents', () => {
    const mine = path.join(repo, 'scripts', 'mine.sh');
    writeFileSync(mine, 'echo sidekick\n');
    const transcript = writeTranscript(
      [toolCall('Bash', { command: 'ls' })],
      'with-subagent',
    );
    const subDir = path.join(tmp, 'transcripts', 'with-subagent', 'subagents');
    mkdirSync(subDir, { recursive: true });
    writeFileSync(
      path.join(subDir, 'agent-a1.jsonl'),
      toolCall('Edit', { file_path: mine }, { at: later(), bg: false }) + '\n',
    );
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo);
    expect(result.decision).toBe('block');
    expect(result.reason).toMatch(/scripts\/mine\.sh/);
    clean();
  });

  it('groups files under the repo they live in, child repos included', () => {
    const child = path.join(repo, 'repos', 'child');
    initRepo(child);
    mkdirSync(path.join(child, 'src'));
    writeFileSync(path.join(child, 'src', 'app.ts'), 'export const a = 1;\n');
    commitAll(child, 'init child');

    const mine = path.join(repo, 'scripts', 'mine.sh');
    const app = path.join(child, 'src', 'app.ts');
    writeFileSync(mine, 'echo both\n');
    writeFileSync(app, 'export const a = 2;\n');
    const transcript = writeTranscript([
      toolCall('Edit', { file_path: mine }, { at: later() }),
      toolCall('MultiEdit', { file_path: app }, { at: later() }),
    ]);
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo);
    expect(result.decision).toBe('block');
    expect(result.reason).toMatch(/2 file\(s\)/);
    expect(result.reason).toMatch(/ws:\n {2}.M scripts\/mine\.sh/);
    expect(result.reason).toMatch(/repos\/child:\n {2}.M src\/app\.ts/);
    git(child, 'checkout', '-q', '--', '.');
    clean();
  });

  it('survives a transcript with broken and unrelated lines', () => {
    const mine = path.join(repo, 'scripts', 'mine.sh');
    writeFileSync(mine, 'echo robust\n');
    const transcript = writeTranscript([
      '{"type":"assistant","message":{"content":"plain text"},"sessionKind":"bg"}',
      '42',
      '{"type":"user","message":{"content":[{"type":"tool_result"}]}}',
      toolCall('Edit', { file_path: mine }, { at: later() }),
      '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Edit"',
    ]);
    const result = runStopHook({ transcript_path: transcript, cwd: repo }, repo);
    expect(result.decision).toBe('block');
    clean();
  });

  it('passes when the transcript is missing or the payload is empty', () => {
    expect(
      runStopHook({ transcript_path: path.join(tmp, 'nope.jsonl'), cwd: repo }, repo).stdout.trim(),
    ).toBe('');
    expect(runStopHook({}, repo).stdout.trim()).toBe('');
  });
});
