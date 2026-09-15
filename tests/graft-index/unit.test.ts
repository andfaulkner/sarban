import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import { spawnSync } from 'node:child_process';
import {
  mkdtempSync,
  rmSync,
  mkdirSync,
  writeFileSync,
  readFileSync,
  copyFileSync,
  existsSync,
  realpathSync,
} from 'node:fs';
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
  env: NodeJS.ProcessEnv = {},
): { code: number; stdout: string; stderr: string } {
  const result = spawnSync('bash', [scriptPath, ...args], {
    cwd,
    encoding: 'utf-8',
    env: { ...process.env, ...env },
  });
  return { code: result.status ?? -1, stdout: result.stdout, stderr: result.stderr };
}

interface FixtureOptions {
  selectedRepos: string[];
  selectedRepoPaths?: Record<string, string>;
  onlyDirsConf?: string;
  repoDirs?: string[];
}

/**
 * Builds a throwaway workspace with the same layout graft-index.sh expects in
 * federation mode: scripts/graft-index.sh + scripts/_load-repo-paths.sh,
 * .claude/selected-repos.txt (+ optional selected-repo-paths.txt),
 * scripts/graft/only-dirs.conf, and whichever repos/<name>[/<subdir>]
 * directories the test wants present. graft's own output would live under
 * graft/children/ (built by `build`) — fixtures that need it write it by hand.
 */
function createFixture(opts: FixtureOptions): { dir: string; scriptPath: string } {
  const dir = mkdtempSync(path.join(tmpdir(), 'graft-index-'));
  mkdirSync(path.join(dir, 'scripts', 'graft'), { recursive: true });
  mkdirSync(path.join(dir, '.claude'), { recursive: true });
  mkdirSync(path.join(dir, 'repos'), { recursive: true });
  writeFileSync(path.join(dir, 'cb'), '#!/usr/bin/env bash\n');

  copyFileSync(GRAFT_INDEX_SRC, path.join(dir, 'scripts', 'graft-index.sh'));
  copyFileSync(LOAD_REPO_PATHS_SRC, path.join(dir, 'scripts', '_load-repo-paths.sh'));

  writeFileSync(
    path.join(dir, '.claude', 'selected-repos.txt'),
    opts.selectedRepos.length ? `${opts.selectedRepos.join('\n')}\n` : '',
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
      repoDirs: ['repos/repo-a', 'repos/repo-b'],
      // repo-c has no directory on disk on purpose (missing-dir case).
    });
  });

  afterAll(() => rmSync(fx.dir, { recursive: true, force: true }));

  it('prints "<name>\\t-" for a repo with no conf override', () => {
    const { stdout } = runScript(fx.scriptPath, ['dirs'], fx.dir);
    expect(stdout.split('\n')).toContain('repo-a\t-');
  });

  it('prints "<name>\\t<subdirs>" for a repo with a conf override', () => {
    const { stdout } = runScript(fx.scriptPath, ['dirs'], fx.dir);
    expect(stdout.split('\n')).toContain('repo-b\tsub1 sub2');
  });

  it('sorts the final list by repo name', () => {
    const { stdout } = runScript(fx.scriptPath, ['dirs'], fx.dir);
    const names = stdout
      .split('\n')
      .filter(Boolean)
      .map((line) => line.split('\t')[0]);
    expect(names).toEqual([...names].sort());
  });

  it('warns to stderr and skips a selected repo missing on disk', () => {
    const { stdout, stderr } = runScript(fx.scriptPath, ['dirs'], fx.dir);
    expect(stderr).toMatch(/missing on disk, skipping: repos\/repo-c/);
    expect(stdout).not.toMatch(/^repo-c\t/m);
  });

  it('reports a selected repo living outside repos/ as not indexable', () => {
    const { stdout, stderr } = runScript(fx.scriptPath, ['dirs'], fx.dir);
    expect(stderr).toMatch(/not indexable \(outside repos\/\): repo-ext -> \/some\/outside\/path/);
    expect(stdout).not.toMatch(/repo-ext/);
  });
});

describe('graft-index.sh run', () => {
  /**
   * Builds a fixture with a stub `npx` on PATH that records its cwd, args,
   * and the three federation-mode env vars to invocation.json, instead of
   * shelling out to real graft — so this only exercises graft-index.sh's own
   * `run` wiring (decision 16), not graft itself.
   */
  function createRunFixture(): { dir: string; scriptPath: string; binDir: string; logPath: string } {
    const dir = mkdtempSync(path.join(tmpdir(), 'graft-index-run-'));
    mkdirSync(path.join(dir, 'scripts'), { recursive: true });
    mkdirSync(path.join(dir, '.claude'), { recursive: true });
    mkdirSync(path.join(dir, 'repos'), { recursive: true });
    writeFileSync(path.join(dir, 'cb'), '#!/usr/bin/env bash\n');
    writeFileSync(path.join(dir, '.claude', 'selected-repos.txt'), '');

    copyFileSync(GRAFT_INDEX_SRC, path.join(dir, 'scripts', 'graft-index.sh'));
    copyFileSync(LOAD_REPO_PATHS_SRC, path.join(dir, 'scripts', '_load-repo-paths.sh'));

    const binDir = path.join(dir, 'stub-bin');
    mkdirSync(binDir, { recursive: true });
    const logPath = path.join(dir, 'invocation.json');
    writeFileSync(
      path.join(binDir, 'npx'),
      `#!/usr/bin/env bash
node -e "
const fs = require('fs');
fs.writeFileSync('${logPath}', JSON.stringify({
  cwd: process.cwd(),
  args: process.argv.slice(1),
  env: {
    GRAFT_CONTEXT_MAP: process.env.GRAFT_CONTEXT_MAP || null,
    GRAFT_NO_GITIGNORE: process.env.GRAFT_NO_GITIGNORE || null,
    GRAFT_NO_IGNORE: process.env.GRAFT_NO_IGNORE || null,
  },
}, null, 2));
" "$@"
exit 0
`,
      { mode: 0o755 },
    );

    return { dir, scriptPath: path.join(dir, 'scripts', 'graft-index.sh'), binDir, logPath };
  }

  it('runs npx graft from repos/ with GRAFT_CONTEXT_MAP, GRAFT_NO_GITIGNORE, GRAFT_NO_IGNORE set', () => {
    const fx = createRunFixture();
    try {
      const { code } = runScript(fx.scriptPath, ['run', '--', 'ask', 'foo', '--in', 'bar/'], fx.dir, {
        PATH: `${fx.binDir}:${process.env.PATH}`,
      });
      expect(code).toBe(0);

      // Bash tracks $PWD logically (symlink-preserving); Node's process.cwd()
      // always calls the OS's getcwd(), which resolves symlinks (e.g. macOS's
      // /tmp -> /private/tmp). Both name the same directory — compare the cwd
      // the stub observed against the realpath, and the env var (computed
      // entirely in bash, never touching process.cwd()) against the raw path.
      const realDir = realpathSync(fx.dir);
      const invocation = JSON.parse(readFileSync(fx.logPath, 'utf-8'));
      expect(invocation.cwd).toBe(path.join(realDir, 'repos'));
      expect(invocation.args).toEqual(['graft', 'ask', 'foo', '--in', 'bar/']);
      expect(invocation.env.GRAFT_CONTEXT_MAP).toBe(`${path.join(fx.dir, 'repos')}=${path.join(fx.dir, 'graft', 'children')}`);
      expect(invocation.env.GRAFT_NO_GITIGNORE).toBe('1');
      expect(invocation.env.GRAFT_NO_IGNORE).toBe('1');
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('strips a leading "--" before passing the rest through', () => {
    const fx = createRunFixture();
    try {
      runScript(fx.scriptPath, ['run', '--', 'map'], fx.dir, {
        PATH: `${fx.binDir}:${process.env.PATH}`,
      });
      const invocation = JSON.parse(readFileSync(fx.logPath, 'utf-8'));
      expect(invocation.args).toEqual(['graft', 'map']);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });
});

describe('graft-index.sh build: refuses on an empty selection', () => {
  it('exits non-zero and never invokes graft when selected-repos.txt is empty', () => {
    const fx = createFixture({ selectedRepos: [] });
    try {
      const { code, stderr } = runScript(fx.scriptPath, ['build'], fx.dir);
      expect(code).not.toBe(0);
      expect(stderr).toMatch(/No indexable repos/);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });
});

describe('graft-index.sh build: writes the roster INDEX.md', () => {
  /**
   * Stub `npx` that, on `graft build <dir> [--only-dir <sub>]...`, writes a
   * fixture wiring.json under the GRAFT_CONTEXT_MAP-mapped child dir, so
   * `build` can run end to end (workspace.json, INDEX.md, stats.json) without
   * shelling out to real graft.
   */
  function createBuildFixture(): { dir: string; scriptPath: string; binDir: string } {
    const dir = mkdtempSync(path.join(tmpdir(), 'graft-index-build-'));
    mkdirSync(path.join(dir, 'scripts', 'graft'), { recursive: true });
    mkdirSync(path.join(dir, '.claude'), { recursive: true });
    mkdirSync(path.join(dir, 'repos', 'repo-a'), { recursive: true });
    mkdirSync(path.join(dir, 'repos', 'repo-b'), { recursive: true });
    writeFileSync(path.join(dir, 'cb'), '#!/usr/bin/env bash\n');
    writeFileSync(path.join(dir, '.claude', 'selected-repos.txt'), 'repo-a\nrepo-b\n');
    writeFileSync(
      path.join(dir, '.claude', 'repo-oneliners.txt'),
      'repo-a\tRepo A one-liner\nrepo-b\tRepo B one-liner\n',
    );

    copyFileSync(GRAFT_INDEX_SRC, path.join(dir, 'scripts', 'graft-index.sh'));
    copyFileSync(LOAD_REPO_PATHS_SRC, path.join(dir, 'scripts', '_load-repo-paths.sh'));

    const binDir = path.join(dir, 'stub-bin');
    mkdirSync(binDir, { recursive: true });
    writeFileSync(
      path.join(binDir, 'npx'),
      `#!/usr/bin/env bash
if [[ "$1" == "graft" && "$2" == "build" ]]; then
  target_dir="$3"
  from="\${GRAFT_CONTEXT_MAP%%=*}"
  to="\${GRAFT_CONTEXT_MAP#*=}"
  child="\${target_dir#$from/}"
  out="$to/$child"
  mkdir -p "$out/.graph"
  echo '{"meta":{"nodeCount":10,"edgeCount":5,"languages":["typescript"]}}' > "$out/.graph/wiring.json"
  echo "✓ wiring: 10 nodes, 5 edges"
  exit 0
fi
exit 0
`,
      { mode: 0o755 },
    );

    return { dir, scriptPath: path.join(dir, 'scripts', 'graft-index.sh'), binDir };
  }

  it('lists every built child in graft/children/_workspace/INDEX.md', () => {
    const fx = createBuildFixture();
    try {
      const { code } = runScript(fx.scriptPath, ['build'], fx.dir, {
        PATH: `${fx.binDir}:${process.env.PATH}`,
      });
      expect(code).toBe(0);

      const indexPath = path.join(fx.dir, 'graft', 'children', '_workspace', 'INDEX.md');
      expect(existsSync(indexPath)).toBe(true);
      const index = readFileSync(indexPath, 'utf-8');
      expect(index).toMatch(/repo-a\/.*10.*5.*Repo A one-liner/);
      expect(index).toMatch(/repo-b\/.*10.*5.*Repo B one-liner/);
      expect(index).toMatch(/relative to `repos\/`/);
      expect(index).toMatch(/\.\/cb graft/);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('writes workspace.json listing every built child, sorted', () => {
    const fx = createBuildFixture();
    try {
      runScript(fx.scriptPath, ['build'], fx.dir, { PATH: `${fx.binDir}:${process.env.PATH}` });
      const ws = JSON.parse(
        readFileSync(path.join(fx.dir, 'graft', 'children', '_workspace', 'workspace.json'), 'utf-8'),
      );
      expect(ws).toEqual({ version: 1, children: ['repo-a', 'repo-b'] });
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });
});

describe('graft-index.sh status', () => {
  function fixtureForStatus() {
    return createFixture({
      selectedRepos: ['repo-a'],
      repoDirs: ['repos/repo-a'],
    });
  }

  function writeWorkspaceJson(dir: string, children: string[]) {
    const wsDir = path.join(dir, 'graft', 'children', '_workspace');
    mkdirSync(wsDir, { recursive: true });
    writeFileSync(path.join(wsDir, 'workspace.json'), JSON.stringify({ version: 1, children }));
  }

  function writeChildFingerprint(dir: string, name: string, onlyDirs?: string[]) {
    const cacheDir = path.join(dir, 'graft', 'children', name, '.cache');
    mkdirSync(cacheDir, { recursive: true });
    const body: Record<string, unknown> = { version: 1, extractor: 'abc' };
    if (onlyDirs) body.onlyDirs = onlyDirs;
    writeFileSync(path.join(cacheDir, 'fingerprint.abc.json'), JSON.stringify(body));
  }

  it('exits 2 and reports no index yet when workspace.json is missing', () => {
    const fx = fixtureForStatus();
    try {
      const { code, stdout } = runScript(fx.scriptPath, ['status'], fx.dir);
      expect(code).toBe(2);
      expect(stdout).toMatch(/graft: no index yet/);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('exits 0 and reports in sync when children and only-dirs match the selection', () => {
    const fx = fixtureForStatus();
    try {
      writeWorkspaceJson(fx.dir, ['repo-a']);
      writeChildFingerprint(fx.dir, 'repo-a'); // no onlyDirs — repo-a has no conf row, expects "-"
      const { code, stdout } = runScript(fx.scriptPath, ['status'], fx.dir);
      expect(code).toBe(0);
      expect(stdout).toMatch(/graft: in sync \(1 repos\)/);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('exits 1 and lists added/removed repos when the selection has drifted', () => {
    const fx = fixtureForStatus();
    try {
      writeWorkspaceJson(fx.dir, ['old-repo']);
      const { code, stdout } = runScript(fx.scriptPath, ['status'], fx.dir);
      expect(code).toBe(1);
      expect(stdout).toMatch(/\+ repo-a/);
      expect(stdout).toMatch(/- old-repo/);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('exits 1 when a child was built with different only-dirs than its conf row', () => {
    const dir = mkdtempSync(path.join(tmpdir(), 'graft-index-'));
    try {
      mkdirSync(path.join(dir, 'scripts', 'graft'), { recursive: true });
      mkdirSync(path.join(dir, '.claude'), { recursive: true });
      mkdirSync(path.join(dir, 'repos', 'repo-a'), { recursive: true });
      writeFileSync(path.join(dir, 'cb'), '#!/usr/bin/env bash\n');
      copyFileSync(GRAFT_INDEX_SRC, path.join(dir, 'scripts', 'graft-index.sh'));
      copyFileSync(LOAD_REPO_PATHS_SRC, path.join(dir, 'scripts', '_load-repo-paths.sh'));
      writeFileSync(path.join(dir, '.claude', 'selected-repos.txt'), 'repo-a\n');
      writeFileSync(path.join(dir, 'scripts', 'graft', 'only-dirs.conf'), 'repo-a\tclasses migrations\n');

      writeWorkspaceJson(dir, ['repo-a']);
      writeChildFingerprint(dir, 'repo-a'); // built whole-repo, but conf now wants classes+migrations

      const { code, stdout } = runScript(path.join(dir, 'scripts', 'graft-index.sh'), ['status'], dir);
      expect(code).toBe(1);
      expect(stdout).toMatch(/repo-a.*expected \[classes migrations\] built \[-\]/);
    } finally {
      rmSync(dir, { recursive: true, force: true });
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
