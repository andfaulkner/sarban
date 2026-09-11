import { describe, it, expect } from 'vitest';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync, copyFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const GRAFT_INDEX_SRC = path.join(REPO_ROOT, 'scripts', 'graft-index.sh');
const LOAD_REPO_PATHS_SRC = path.join(REPO_ROOT, 'scripts', '_load-repo-paths.sh');
const HOOK_SRC = path.join(REPO_ROOT, 'scripts', 'hooks', 'graft-selection-check.sh');

/**
 * Builds a throwaway workspace laid out the way graft-selection-check.sh
 * expects: scripts/graft-index.sh + scripts/_load-repo-paths.sh, the hook
 * itself, .claude/selected-repos.txt, and (optionally) a
 * graft/.cache/fingerprint.*.json to simulate a prior build.
 */
function createFixture(opts: { selectedRepos: string[]; fingerprintOnlyDirs?: string[] }): string {
  const dir = mkdtempSync(path.join(tmpdir(), 'graft-hook-'));
  mkdirSync(path.join(dir, 'scripts', 'hooks'), { recursive: true });
  mkdirSync(path.join(dir, 'scripts', 'graft'), { recursive: true });
  mkdirSync(path.join(dir, '.claude'), { recursive: true });
  mkdirSync(path.join(dir, 'tests'), { recursive: true });
  mkdirSync(path.join(dir, 'repos', 'repo-a'), { recursive: true });
  writeFileSync(path.join(dir, 'cb'), '#!/usr/bin/env bash\n');

  copyFileSync(GRAFT_INDEX_SRC, path.join(dir, 'scripts', 'graft-index.sh'));
  copyFileSync(LOAD_REPO_PATHS_SRC, path.join(dir, 'scripts', '_load-repo-paths.sh'));
  copyFileSync(HOOK_SRC, path.join(dir, 'scripts', 'hooks', 'graft-selection-check.sh'));

  writeFileSync(path.join(dir, '.claude', 'selected-repos.txt'), `${opts.selectedRepos.join('\n')}\n`);

  if (opts.fingerprintOnlyDirs) {
    const cacheDir = path.join(dir, 'graft', '.cache');
    mkdirSync(cacheDir, { recursive: true });
    writeFileSync(
      path.join(cacheDir, 'fingerprint.abc123.json'),
      JSON.stringify({ version: 1, extractor: 'abc123', onlyDirs: opts.fingerprintOnlyDirs }),
    );
  }

  return dir;
}

function runHook(dir: string): { code: number; stdout: string; stderr: string } {
  const result = spawnSync('bash', [path.join(dir, 'scripts', 'hooks', 'graft-selection-check.sh')], {
    cwd: dir,
    encoding: 'utf-8',
    env: { ...process.env, CLAUDE_PROJECT_DIR: dir },
  });
  return { code: result.status ?? -1, stdout: result.stdout, stderr: result.stderr };
}

describe('graft-selection-check.sh', () => {
  it('prints nothing and exits 0 when the index matches the current selection', () => {
    const dir = createFixture({
      selectedRepos: ['repo-a'],
      fingerprintOnlyDirs: ['cb', 'repos/repo-a', 'scripts', 'tests'],
    });
    try {
      const { code, stdout } = runHook(dir);
      expect(code).toBe(0);
      expect(stdout.trim()).toBe('');
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it('exits 0 and surfaces a drift nudge when the fingerprint no longer matches', () => {
    const dir = createFixture({
      selectedRepos: ['repo-a'],
      fingerprintOnlyDirs: ['cb', 'scripts', 'tests', 'repos/old-repo'],
    });
    try {
      const { code, stdout } = runHook(dir);
      expect(code).toBe(0);
      const parsed = JSON.parse(stdout);
      expect(parsed.hookSpecificOutput.additionalContext).toBe(
        'graft: index built for a different repo selection - run ./cb graft build',
      );
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it('exits 0 and surfaces a no-index nudge when no fingerprint exists', () => {
    const dir = createFixture({ selectedRepos: ['repo-a'] });
    try {
      const { code, stdout } = runHook(dir);
      expect(code).toBe(0);
      const parsed = JSON.parse(stdout);
      expect(parsed.hookSpecificOutput.additionalContext).toBe('graft: no index yet - run ./cb graft build');
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it('finishes in well under 2 seconds (no graft/npx invocation)', () => {
    const dir = createFixture({ selectedRepos: ['repo-a'] });
    try {
      const start = Date.now();
      runHook(dir);
      expect(Date.now() - start).toBeLessThan(2000);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
});
