import { describe, it, expect } from 'vitest';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync, copyFileSync, utimesSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const GRAFT_INDEX_SRC = path.join(REPO_ROOT, 'scripts', 'graft-index.sh');
const LOAD_REPO_PATHS_SRC = path.join(REPO_ROOT, 'scripts', '_load-repo-paths.sh');

function runScript(scriptPath: string, args: string[], cwd: string): { code: number; stdout: string } {
  const result = spawnSync('bash', [scriptPath, ...args], { cwd, encoding: 'utf-8' });
  return { code: result.status ?? -1, stdout: result.stdout };
}

/**
 * Builds a throwaway workspace with a single selected repo (repos/repo-a) and
 * an empty graft/ dir, so tests can drop a webpack.config.ts and/or a
 * graft/xrepo-*.md node at controlled mtimes.
 */
function createFixture(): { dir: string; scriptPath: string } {
  const dir = mkdtempSync(path.join(tmpdir(), 'graft-nodes-stale-'));
  mkdirSync(path.join(dir, 'scripts', 'graft'), { recursive: true });
  mkdirSync(path.join(dir, '.claude'), { recursive: true });
  mkdirSync(path.join(dir, 'tests'), { recursive: true });
  mkdirSync(path.join(dir, 'repos', 'repo-a'), { recursive: true });
  mkdirSync(path.join(dir, 'graft'), { recursive: true });
  writeFileSync(path.join(dir, 'cb'), '#!/usr/bin/env bash\n');

  copyFileSync(GRAFT_INDEX_SRC, path.join(dir, 'scripts', 'graft-index.sh'));
  copyFileSync(LOAD_REPO_PATHS_SRC, path.join(dir, 'scripts', '_load-repo-paths.sh'));
  writeFileSync(path.join(dir, '.claude', 'selected-repos.txt'), 'repo-a\n');

  return { dir, scriptPath: path.join(dir, 'scripts', 'graft-index.sh') };
}

describe('graft-index.sh nodes-stale', () => {
  it('exits 1 when no graft/xrepo-*.md node exists yet', () => {
    const fx = createFixture();
    try {
      const { code } = runScript(fx.scriptPath, ['nodes-stale'], fx.dir);
      expect(code).toBe(1);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('exits 0 when the newest federation config predates the newest node', () => {
    const fx = createFixture();
    try {
      const configPath = path.join(fx.dir, 'repos', 'repo-a', 'webpack.config.ts');
      writeFileSync(configPath, '// config\n');
      const past = new Date(Date.now() - 60_000);
      utimesSync(configPath, past, past);

      // Node written after the (backdated) config, so it's the newer of the two.
      writeFileSync(path.join(fx.dir, 'graft', 'xrepo-roster.md'), '# roster\n');

      const { code } = runScript(fx.scriptPath, ['nodes-stale'], fx.dir);
      expect(code).toBe(0);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('exits 1 when a federation config is newer than the newest node', () => {
    const fx = createFixture();
    try {
      const nodePath = path.join(fx.dir, 'graft', 'xrepo-roster.md');
      writeFileSync(nodePath, '# roster\n');
      const past = new Date(Date.now() - 60_000);
      utimesSync(nodePath, past, past);

      // Written after (and thus newer than) the backdated node.
      writeFileSync(path.join(fx.dir, 'repos', 'repo-a', 'webpack.config.ts'), '// config\n');

      const { code } = runScript(fx.scriptPath, ['nodes-stale'], fx.dir);
      expect(code).toBe(1);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('exits 1 when package.json is newer than the newest node', () => {
    const fx = createFixture();
    try {
      const nodePath = path.join(fx.dir, 'graft', 'xrepo-roster.md');
      writeFileSync(nodePath, '# roster\n');
      const past = new Date(Date.now() - 60_000);
      utimesSync(nodePath, past, past);

      writeFileSync(path.join(fx.dir, 'repos', 'repo-a', 'package.json'), '{"name":"repo-a"}\n');

      const { code } = runScript(fx.scriptPath, ['nodes-stale'], fx.dir);
      expect(code).toBe(1);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('finishes in well under a second', () => {
    const fx = createFixture();
    try {
      writeFileSync(path.join(fx.dir, 'graft', 'xrepo-roster.md'), '# roster\n');
      const start = Date.now();
      runScript(fx.scriptPath, ['nodes-stale'], fx.dir);
      expect(Date.now() - start).toBeLessThan(1000);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });
});
