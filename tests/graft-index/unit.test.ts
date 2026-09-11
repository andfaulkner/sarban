import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync, copyFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const GRAFT_INDEX_SRC = path.join(REPO_ROOT, 'scripts', 'graft-index.sh');
const LOAD_REPO_PATHS_SRC = path.join(REPO_ROOT, 'scripts', '_load-repo-paths.sh');

/**
 * Runs scripts/graft-index.sh with spawnSync (not execFileSync) so stdout and
 * stderr are always captured, including on a zero exit — `dirs` exits 0 even
 * when it warns to stderr about a skipped repo, so a helper that only reads
 * stderr from a thrown error (as tests/hooks does) would miss those warnings.
 */
function runScript(
  scriptPath: string,
  args: string[],
  cwd: string,
): { code: number; stdout: string; stderr: string } {
  const result = spawnSync('bash', [scriptPath, ...args], { cwd, encoding: 'utf-8' });
  return { code: result.status ?? -1, stdout: result.stdout, stderr: result.stderr };
}

interface FixtureOptions {
  selectedRepos: string[];
  selectedRepoPaths?: Record<string, string>;
  onlyDirsConf?: string;
  repoDirs?: string[];
}

/**
 * Builds a throwaway workspace with the same layout graft-index.sh expects:
 * scripts/graft-index.sh + scripts/_load-repo-paths.sh, .claude/selected-repos.txt
 * (+ optional selected-repo-paths.txt), scripts/graft/only-dirs.conf, and
 * whichever repos/<name>[/<subdir>] directories the test wants present.
 */
function createFixture(opts: FixtureOptions): { dir: string; scriptPath: string } {
  const dir = mkdtempSync(path.join(tmpdir(), 'graft-index-'));
  mkdirSync(path.join(dir, 'scripts', 'graft'), { recursive: true });
  mkdirSync(path.join(dir, '.claude'), { recursive: true });
  mkdirSync(path.join(dir, 'tests'), { recursive: true });
  mkdirSync(path.join(dir, 'repos'), { recursive: true });
  writeFileSync(path.join(dir, 'cb'), '#!/usr/bin/env bash\n');

  copyFileSync(GRAFT_INDEX_SRC, path.join(dir, 'scripts', 'graft-index.sh'));
  copyFileSync(LOAD_REPO_PATHS_SRC, path.join(dir, 'scripts', '_load-repo-paths.sh'));

  writeFileSync(
    path.join(dir, '.claude', 'selected-repos.txt'),
    `${opts.selectedRepos.join('\n')}\n`,
  );

  if (opts.selectedRepoPaths) {
    const rows = Object.entries(opts.selectedRepoPaths).map(([name, p]) => `${name}\t${p}`);
    writeFileSync(path.join(dir, '.claude', 'selected-repo-paths.txt'), `${rows.join('\n')}\n`);
  }

  if (opts.onlyDirsConf !== undefined) {
    writeFileSync(path.join(dir, 'scripts', 'graft', 'only-dirs.conf'), opts.onlyDirsConf);
  }

  for (const rel of opts.repoDirs ?? []) {
    mkdirSync(path.join(dir, rel), { recursive: true });
  }

  return { dir, scriptPath: path.join(dir, 'scripts', 'graft-index.sh') };
}

describe('graft-index.sh dirs', () => {
  let fx: { dir: string; scriptPath: string };

  beforeAll(() => {
    fx = createFixture({
      // Order is deliberately not alphabetical — the script must sort its output.
      selectedRepos: ['repo-c', 'repo-b', 'repo-a', 'repo-ext'],
      selectedRepoPaths: { 'repo-ext': '/some/outside/path' },
      onlyDirsConf: '# comment\nrepo-b\tsub1 sub2\n',
      repoDirs: ['repos/repo-a', 'repos/repo-b/sub1', 'repos/repo-b/sub2'],
      // repo-c has no directory on disk on purpose (missing-dir case).
    });
  });

  afterAll(() => rmSync(fx.dir, { recursive: true, force: true }));

  it('expands a repo with no conf override to repos/<name>', () => {
    const { stdout } = runScript(fx.scriptPath, ['dirs'], fx.dir);
    expect(stdout.split('\n')).toContain('repos/repo-a');
  });

  it('expands a repo with a conf override to repos/<name>/<subdir> per subdir', () => {
    const { stdout } = runScript(fx.scriptPath, ['dirs'], fx.dir);
    const lines = stdout.split('\n');
    expect(lines).toContain('repos/repo-b/sub1');
    expect(lines).toContain('repos/repo-b/sub2');
    expect(lines).not.toContain('repos/repo-b');
  });

  it('sorts the final list', () => {
    const { stdout } = runScript(fx.scriptPath, ['dirs'], fx.dir);
    const lines = stdout.split('\n').filter(Boolean);
    expect(lines).toEqual([...lines].sort());
  });

  it('warns to stderr and skips a selected repo missing on disk', () => {
    const { stdout, stderr } = runScript(fx.scriptPath, ['dirs'], fx.dir);
    expect(stderr).toMatch(/missing on disk, skipping: repos\/repo-c/);
    expect(stdout.split('\n')).not.toContain('repos/repo-c');
  });

  it('reports a selected repo living outside repos/ as not indexable', () => {
    const { stdout, stderr } = runScript(fx.scriptPath, ['dirs'], fx.dir);
    expect(stderr).toMatch(/not indexable \(outside repos\/\): repo-ext -> \/some\/outside\/path/);
    expect(stdout).not.toMatch(/repo-ext/);
  });

  it('always includes the workspace base paths (scripts, tests, cb)', () => {
    const { stdout } = runScript(fx.scriptPath, ['dirs'], fx.dir);
    const lines = stdout.split('\n');
    expect(lines).toContain('scripts');
    expect(lines).toContain('tests');
    expect(lines).toContain('cb');
  });
});

describe('graft-index.sh status', () => {
  // The fixed set `dirs` computes for this fixture: cb, repos/repo-a, scripts,
  // tests (repo-ext is not indexable and is never part of the computed set).
  const EXPECTED_DIRS = ['cb', 'repos/repo-a', 'scripts', 'tests'];

  function fixtureForStatus() {
    return createFixture({
      selectedRepos: ['repo-a'],
      repoDirs: ['repos/repo-a'],
    });
  }

  it('exits 2 and reports no index yet when no fingerprint exists', () => {
    const fx = fixtureForStatus();
    try {
      const { code, stdout } = runScript(fx.scriptPath, ['status'], fx.dir);
      expect(code).toBe(2);
      expect(stdout).toMatch(/graft: no index yet/);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('exits 0 and reports in sync when the fingerprint matches the current selection', () => {
    const fx = fixtureForStatus();
    try {
      const cacheDir = path.join(fx.dir, 'graft', '.cache');
      mkdirSync(cacheDir, { recursive: true });
      writeFileSync(
        path.join(cacheDir, 'fingerprint.abc123.json'),
        JSON.stringify({ version: 1, extractor: 'abc123', onlyDirs: EXPECTED_DIRS }),
      );
      const { code, stdout } = runScript(fx.scriptPath, ['status'], fx.dir);
      expect(code).toBe(0);
      expect(stdout).toMatch(/graft: in sync \(4 paths\)/);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('exits 1 and lists added/removed paths when the fingerprint has drifted', () => {
    const fx = fixtureForStatus();
    try {
      const cacheDir = path.join(fx.dir, 'graft', '.cache');
      mkdirSync(cacheDir, { recursive: true });
      const staleDirs = ['cb', 'scripts', 'tests', 'repos/old-repo'];
      writeFileSync(
        path.join(cacheDir, 'fingerprint.def456.json'),
        JSON.stringify({ version: 1, extractor: 'def456', onlyDirs: staleDirs }),
      );
      const { code, stdout } = runScript(fx.scriptPath, ['status'], fx.dir);
      expect(code).toBe(1);
      expect(stdout).toMatch(/\+ repos\/repo-a/);
      expect(stdout).toMatch(/- repos\/old-repo/);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });
});

describe('graft-index.sh -h', () => {
  it('prints usage and exits 0', () => {
    const fx = createFixture({ selectedRepos: [] });
    try {
      const { code, stdout } = runScript(fx.scriptPath, ['-h'], fx.dir);
      expect(code).toBe(0);
      expect(stdout).toMatch(/Usage: \.\/cb graft <command>/);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });
});
