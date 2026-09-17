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
 * itself, .claude/selected-repos.txt, a stub `npx` (so a background build the
 * hook kicks off never shells out to the real graft package), and optionally
 * a graft/children/_workspace/workspace.json (a prior build) and/or a
 * graft/children/<name>/xrepo-*.md (a prior bridge-node run).
 */
function createFixture(opts: {
  selectedRepos: string[];
  workspaceChildren?: string[];
  withXrepoNode?: boolean;
}): { dir: string; binDir: string } {
  const dir = mkdtempSync(path.join(tmpdir(), 'graft-hook-'));
  mkdirSync(path.join(dir, 'scripts', 'hooks'), { recursive: true });
  mkdirSync(path.join(dir, 'scripts', 'graft'), { recursive: true });
  mkdirSync(path.join(dir, '.claude'), { recursive: true });
  mkdirSync(path.join(dir, 'repos', 'repo-a'), { recursive: true });
  mkdirSync(path.join(dir, 'graft'), { recursive: true });
  const binDir = path.join(dir, 'stub-bin');
  mkdirSync(binDir, { recursive: true });
  writeFileSync(path.join(dir, 'cb'), '#!/usr/bin/env bash\n');

  copyFileSync(GRAFT_INDEX_SRC, path.join(dir, 'scripts', 'graft-index.sh'));
  copyFileSync(LOAD_REPO_PATHS_SRC, path.join(dir, 'scripts', '_load-repo-paths.sh'));
  copyFileSync(HOOK_SRC, path.join(dir, 'scripts', 'hooks', 'graft-selection-check.sh'));

  writeFileSync(path.join(dir, '.claude', 'selected-repos.txt'), `${opts.selectedRepos.join('\n')}\n`);

  if (opts.workspaceChildren) {
    const wsDir = path.join(dir, 'graft', 'children', '_workspace');
    mkdirSync(wsDir, { recursive: true });
    writeFileSync(
      path.join(wsDir, 'workspace.json'),
      JSON.stringify({ version: 1, children: opts.workspaceChildren }),
    );
    for (const child of opts.workspaceChildren) {
      mkdirSync(path.join(dir, 'graft', 'children', child, '.cache'), { recursive: true });
      writeFileSync(
        path.join(dir, 'graft', 'children', child, '.cache', 'fingerprint.abc.json'),
        JSON.stringify({ version: 1, extractor: 'abc' }),
      );
    }
  }

  if (opts.withXrepoNode) {
    mkdirSync(path.join(dir, 'graft', 'children', 'repo-a'), { recursive: true });
    writeFileSync(path.join(dir, 'graft', 'children', 'repo-a', 'xrepo-roster.md'), '# roster\n');
  }

  // A no-op `npx` so a background `graft build` the hook starts never shells
  // out to the real package or the network.
  writeFileSync(path.join(binDir, 'npx'), '#!/usr/bin/env bash\nexit 0\n', { mode: 0o755 });

  return { dir, binDir };
}

function runHook(fx: { dir: string; binDir: string }): { code: number; stdout: string } {
  const result = spawnSync('bash', [path.join(fx.dir, 'scripts', 'hooks', 'graft-selection-check.sh')], {
    cwd: fx.dir,
    encoding: 'utf-8',
    env: { ...process.env, CLAUDE_PROJECT_DIR: fx.dir, HOME: fx.dir, PATH: `${fx.binDir}:${process.env.PATH}` },
  });
  return { code: result.status ?? -1, stdout: result.stdout };
}

describe('graft-selection-check.sh (self-healing)', () => {
  it('prints nothing and exits 0 when the index is in sync and bridge nodes are fresh', () => {
    const fx = createFixture({
      selectedRepos: ['repo-a'],
      workspaceChildren: ['repo-a'],
      withXrepoNode: true,
    });
    try {
      const { code, stdout } = runHook(fx);
      expect(code).toBe(0);
      expect(stdout.trim()).toBe('');
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('starts a background build and prints one line when the workspace children have drifted', () => {
    const fx = createFixture({
      selectedRepos: ['repo-a'],
      workspaceChildren: ['old-repo'],
      withXrepoNode: true,
    });
    try {
      const { code, stdout } = runHook(fx);
      expect(code).toBe(0);
      expect(stdout.trim()).toBe('graft: rebuilding index in the background');
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('starts a background build and prints one line when no index exists yet', () => {
    const fx = createFixture({ selectedRepos: ['repo-a'] });
    try {
      const { code, stdout } = runHook(fx);
      expect(code).toBe(0);
      expect(stdout.trim()).toBe('graft: rebuilding index in the background');
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('starts a background bridge-node refresh and prints one line when in sync but nodes are stale', () => {
    const fx = createFixture({
      selectedRepos: ['repo-a'],
      workspaceChildren: ['repo-a'],
      // withXrepoNode omitted — no graft/children/*/xrepo-*.md exists, so nodes-stale exits 1.
    });
    try {
      const { code, stdout } = runHook(fx);
      expect(code).toBe(0);
      expect(stdout.trim()).toBe('graft: refreshing cross-repo nodes in the background');
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('finishes in well under 2 seconds even when it starts a background build', () => {
    const fx = createFixture({ selectedRepos: ['repo-a'] });
    try {
      const start = Date.now();
      runHook(fx);
      expect(Date.now() - start).toBeLessThan(2000);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });
});
