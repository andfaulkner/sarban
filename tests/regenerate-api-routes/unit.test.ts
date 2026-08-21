import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { execaSync } from 'execa';
import {
  mkdirSync,
  rmSync,
  writeFileSync,
  readFileSync,
  existsSync,
} from 'fs';
import { join } from 'path';
import { tmpdir } from 'os';

const SCRIPT_PATH = join(
  __dirname,
  '..',
  '..',
  'scripts',
  'recreate-api-routes',
  'regenerate-api-route-map.sh',
);

function runScript(
  args: string[] = [],
  opts?: { stdin?: string; env?: Record<string, string> },
): { stdout: string; stderr: string; exitCode: number } {
  try {
    const result = execaSync('bash', [SCRIPT_PATH, ...args], {
      input: opts?.stdin ?? 'n\n',
      timeout: 15_000,
      env: { ...process.env, ...opts?.env, TERM: 'dumb' },
    });
    return {
      stdout: result.stdout,
      stderr: result.stderr,
      exitCode: result.exitCode ?? 0,
    };
  } catch (err: any) {
    return {
      stdout: err.stdout ?? '',
      stderr: err.stderr ?? '',
      exitCode: err.exitCode ?? 1,
    };
  }
}

// ─── Syntax ─────────────────────────────────────────────────────────────────

describe('script syntax', () => {
  it('passes bash -n', () => {
    execaSync('bash', ['-n', SCRIPT_PATH]);
  });
});

// ─── Confirmation prompt ────────────────────────────────────────────────────

describe('confirmation prompt', () => {
  it('cancels when user responds "n"', () => {
    const { stdout, exitCode } = runScript([], { stdin: 'n\n' });
    expect(stdout).toContain('Cancelled');
    expect(exitCode).toBe(0);
  });

  it('cancels when user responds with empty input (default N)', () => {
    const { stdout, exitCode } = runScript([], { stdin: '\n' });
    expect(stdout).toContain('Cancelled');
    expect(exitCode).toBe(0);
  });

  it('shows the WARNING about runtime', () => {
    const { stdout } = runScript([], { stdin: 'n\n' });
    expect(stdout).toContain('20-40 minutes');
  });
});

// ─── Last-run date display ──────────────────────────────────────────────────

describe('last-run date display', () => {
  let tmpDir: string;
  let origScriptDir: string;

  beforeEach(() => {
    tmpDir = join(
      tmpdir(),
      `regen-test-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    );
    mkdirSync(tmpDir, { recursive: true });
    mkdirSync(join(tmpDir, 'docs', 'reference'), { recursive: true });
    mkdirSync(join(tmpDir, 'scripts', 'recreate-api-routes'), {
      recursive: true,
    });
  });

  afterEach(() => {
    rmSync(tmpDir, { recursive: true, force: true });
  });

  it('shows "from file header" when no last-run.txt but output file exists', () => {
    writeFileSync(
      join(tmpDir, 'docs', 'reference', 'api-route-map.md'),
      '# Title\n\nGenerated: 2026-05-18\nSource: test\n\nContent here',
    );

    const scriptContent = readFileSync(SCRIPT_PATH, 'utf8');
    const patchedScript = scriptContent
      .replace(
        /WORKSPACE_DIR=.*$/m,
        `WORKSPACE_DIR="${tmpDir}"`,
      )
      .replace(
        /LAST_RUN_FILE=.*$/m,
        `LAST_RUN_FILE="${join(tmpDir, 'scripts', 'recreate-api-routes', 'last-run.txt')}"`,
      )
      .replace(
        /OUTPUT_FILE=.*$/m,
        `OUTPUT_FILE="${join(tmpDir, 'docs', 'reference', 'api-route-map.md')}"`,
      );

    const patchedPath = join(tmpDir, 'test-script.sh');
    writeFileSync(patchedPath, patchedScript, { mode: 0o755 });

    const { stdout } = (() => {
      try {
        const r = execaSync('bash', [patchedPath], {
          input: 'n\n',
          timeout: 10_000,
          env: { ...process.env, TERM: 'dumb' },
        });
        return { stdout: r.stdout };
      } catch (err: any) {
        return { stdout: err.stdout ?? '' };
      }
    })();

    expect(stdout).toContain('2026-05-18');
    expect(stdout).toContain('from file header');
  });

  it('shows days ago when last-run.txt exists', () => {
    const today = new Date().toISOString().slice(0, 10);
    writeFileSync(
      join(tmpDir, 'scripts', 'recreate-api-routes', 'last-run.txt'),
      today,
    );

    const scriptContent = readFileSync(SCRIPT_PATH, 'utf8');
    const patchedScript = scriptContent
      .replace(
        /WORKSPACE_DIR=.*$/m,
        `WORKSPACE_DIR="${tmpDir}"`,
      )
      .replace(
        /LAST_RUN_FILE=.*$/m,
        `LAST_RUN_FILE="${join(tmpDir, 'scripts', 'recreate-api-routes', 'last-run.txt')}"`,
      )
      .replace(
        /OUTPUT_FILE=.*$/m,
        `OUTPUT_FILE="${join(tmpDir, 'docs', 'reference', 'api-route-map.md')}"`,
      );

    const patchedPath = join(tmpDir, 'test-script.sh');
    writeFileSync(patchedPath, patchedScript, { mode: 0o755 });

    const { stdout } = (() => {
      try {
        const r = execaSync('bash', [patchedPath], {
          input: 'n\n',
          timeout: 10_000,
          env: { ...process.env, TERM: 'dumb' },
        });
        return { stdout: r.stdout };
      } catch (err: any) {
        return { stdout: err.stdout ?? '' };
      }
    })();

    expect(stdout).toContain(today);
    expect(stdout).toContain('days ago');
  });

  it('shows recency warning when last run was <7 days ago', () => {
    const today = new Date().toISOString().slice(0, 10);
    writeFileSync(
      join(tmpDir, 'scripts', 'recreate-api-routes', 'last-run.txt'),
      today,
    );

    const scriptContent = readFileSync(SCRIPT_PATH, 'utf8');
    const patchedScript = scriptContent
      .replace(
        /WORKSPACE_DIR=.*$/m,
        `WORKSPACE_DIR="${tmpDir}"`,
      )
      .replace(
        /LAST_RUN_FILE=.*$/m,
        `LAST_RUN_FILE="${join(tmpDir, 'scripts', 'recreate-api-routes', 'last-run.txt')}"`,
      )
      .replace(
        /OUTPUT_FILE=.*$/m,
        `OUTPUT_FILE="${join(tmpDir, 'docs', 'reference', 'api-route-map.md')}"`,
      );

    const patchedPath = join(tmpDir, 'test-script.sh');
    writeFileSync(patchedPath, patchedScript, { mode: 0o755 });

    const { stdout } = (() => {
      try {
        const r = execaSync('bash', [patchedPath], {
          input: 'n\n',
          timeout: 10_000,
          env: { ...process.env, TERM: 'dumb' },
        });
        return { stdout: r.stdout };
      } catch (err: any) {
        return { stdout: err.stdout ?? '' };
      }
    })();

    expect(stdout).toContain('likely unnecessary');
  });

  it('shows fresh generation message when no file and no last-run', () => {
    const scriptContent = readFileSync(SCRIPT_PATH, 'utf8');
    const patchedScript = scriptContent
      .replace(
        /WORKSPACE_DIR=.*$/m,
        `WORKSPACE_DIR="${tmpDir}"`,
      )
      .replace(
        /LAST_RUN_FILE=.*$/m,
        `LAST_RUN_FILE="${join(tmpDir, 'scripts', 'recreate-api-routes', 'last-run.txt')}"`,
      )
      .replace(
        /OUTPUT_FILE=.*$/m,
        `OUTPUT_FILE="${join(tmpDir, 'docs', 'reference', 'api-route-map.md')}"`,
      );

    const patchedPath = join(tmpDir, 'test-script.sh');
    writeFileSync(patchedPath, patchedScript, { mode: 0o755 });

    const { stdout } = (() => {
      try {
        const r = execaSync('bash', [patchedPath], {
          input: 'n\n',
          timeout: 10_000,
          env: { ...process.env, TERM: 'dumb' },
        });
        return { stdout: r.stdout };
      } catch (err: any) {
        return { stdout: err.stdout ?? '' };
      }
    })();

    expect(stdout).toContain('fresh generation');
  });
});
