import { describe, it, expect } from 'vitest';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync, readFileSync, copyFileSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const CB_GIT_SRC = path.join(REPO_ROOT, 'scripts', 'cb-git');

/**
 * Builds a throwaway workspace with a single selected repo (a real git repo
 * under repos/repo-a, with a second branch to check out) and a stub
 * `graft-index.sh` that records its own invocations to invocations.log
 * instead of doing any real graft work — so this test verifies cb-git's own
 * wiring (does it call the script, does it honor GRAFT_SKIP_BUILD) without
 * depending on graft-index.sh's internals at all.
 */
function createFixture(): { dir: string; logPath: string } {
  const dir = mkdtempSync(path.join(tmpdir(), 'cb-git-graft-trigger-'));
  mkdirSync(path.join(dir, 'scripts'), { recursive: true });
  mkdirSync(path.join(dir, '.claude'), { recursive: true });
  mkdirSync(path.join(dir, 'repos'), { recursive: true });
  copyFileSync(CB_GIT_SRC, path.join(dir, 'scripts', 'cb-git'));
  writeFileSync(path.join(dir, '.claude', 'selected-repos.txt'), 'repo-a\n');

  const repoDir = path.join(dir, 'repos', 'repo-a');
  mkdirSync(repoDir, { recursive: true });
  spawnSync('git', ['init', '-q'], { cwd: repoDir });
  spawnSync('git', ['-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-q', '--allow-empty', '-m', 'init'], {
    cwd: repoDir,
  });
  spawnSync('git', ['branch', 'feature-x'], { cwd: repoDir });

  const logPath = path.join(dir, 'invocations.log');
  writeFileSync(
    path.join(dir, 'scripts', 'graft-index.sh'),
    `#!/usr/bin/env bash\necho "$@" >> "$(dirname "$0")/../invocations.log"\nexit 0\n`,
    { mode: 0o755 },
  );

  return { dir, logPath };
}

function runCheckout(dir: string, branch: string, env: NodeJS.ProcessEnv = {}) {
  return spawnSync('bash', [path.join(dir, 'scripts', 'cb-git'), 'checkout', branch], {
    cwd: dir,
    encoding: 'utf-8',
    env: { ...process.env, ...env },
  });
}

describe('cb-git checkout: graft background-build trigger', () => {
  it('calls the stubbed graft-index.sh once after a successful checkout', () => {
    const fx = createFixture();
    try {
      runCheckout(fx.dir, 'feature-x');
      expect(existsSync(fx.logPath)).toBe(true);
      const invocations = readFileSync(fx.logPath, 'utf-8').trim().split('\n');
      expect(invocations).toEqual(['build --background']);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('never calls graft-index.sh when GRAFT_SKIP_BUILD=1', () => {
    const fx = createFixture();
    try {
      runCheckout(fx.dir, 'feature-x', { GRAFT_SKIP_BUILD: '1' });
      expect(existsSync(fx.logPath)).toBe(false);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });
});
