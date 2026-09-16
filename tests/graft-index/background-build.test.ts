import { describe, it, expect } from 'vitest';
import { spawnSync } from 'node:child_process';
import {
  mkdtempSync,
  rmSync,
  mkdirSync,
  writeFileSync,
  readFileSync,
  copyFileSync,
  existsSync,
  utimesSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const GRAFT_INDEX_SRC = path.join(REPO_ROOT, 'scripts', 'graft-index.sh');
const LOAD_REPO_PATHS_SRC = path.join(REPO_ROOT, 'scripts', '_load-repo-paths.sh');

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

/**
 * Builds a throwaway workspace with a single selected repo (repos/repo-a) and
 * a stub `npx` on PATH (via `stub-bin/`) so `cmd_build` never shells out to
 * the real graft package or the network. On `graft build <dir> ...` the stub
 * writes a fixture wiring.json under the GRAFT_CONTEXT_MAP-mapped child dir
 * (graft/children/repo-a/.graph/wiring.json), exactly where the federation-mode
 * script expects to find it. Pass `withStateJs: true` to also drop a minimal,
 * real `patchStats` implementation at the path graft-index.sh's `refresh_stats`
 * expects, so the stats.json refresh can be exercised end to end.
 */
function createFixture(opts: { withStateJs?: boolean } = {}): { dir: string; scriptPath: string; binDir: string } {
  const dir = mkdtempSync(path.join(tmpdir(), 'graft-bg-build-'));
  mkdirSync(path.join(dir, 'scripts', 'graft'), { recursive: true });
  mkdirSync(path.join(dir, '.claude'), { recursive: true });
  mkdirSync(path.join(dir, 'repos', 'repo-a'), { recursive: true });
  const binDir = path.join(dir, 'stub-bin');
  mkdirSync(binDir, { recursive: true });
  writeFileSync(path.join(dir, 'cb'), '#!/usr/bin/env bash\n');

  copyFileSync(GRAFT_INDEX_SRC, path.join(dir, 'scripts', 'graft-index.sh'));
  copyFileSync(LOAD_REPO_PATHS_SRC, path.join(dir, 'scripts', '_load-repo-paths.sh'));
  writeFileSync(path.join(dir, '.claude', 'selected-repos.txt'), 'repo-a\n');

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
  cat > "$out/.graph/wiring.json" <<'EOF'
{"meta":{"nodeCount":42,"edgeCount":7,"languages":["typescript"]}}
EOF
  echo "✓ wiring: 42 nodes, 7 edges"
fi
exit 0
`,
    { mode: 0o755 },
  );

  if (opts.withStateJs) {
    const utilDir = path.join(dir, 'node_modules', '@nanonets', 'graft', 'dist', 'util');
    mkdirSync(utilDir, { recursive: true });
    writeFileSync(
      path.join(dir, 'node_modules', '@nanonets', 'graft', 'package.json'),
      JSON.stringify({ name: '@nanonets/graft', version: '0.18.0', type: 'module' }),
    );
    writeFileSync(
      path.join(utilDir, 'state.js'),
      `
      import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
      import { join, dirname, isAbsolute } from 'node:path';
      function resolveContextDir(projectDir) {
        const override = process.env.GRAFT_DIR;
        if (!override) return join(projectDir, 'graft');
        return isAbsolute(override) ? override : join(projectDir, override);
      }
      function statsPath(d) { return join(resolveContextDir(d), '.cache', 'stats.json'); }
      function readJson(p) { try { return JSON.parse(readFileSync(p, 'utf8')); } catch { return null; } }
      export function readStats(d) { return readJson(statsPath(d)); }
      export function patchStats(d, patch) {
        const next = { ...(readStats(d) ?? {}), ...patch };
        mkdirSync(dirname(statsPath(d)), { recursive: true });
        writeFileSync(statsPath(d), JSON.stringify(next));
        return next;
      }
      `,
    );
  }

  return { dir, scriptPath: path.join(dir, 'scripts', 'graft-index.sh'), binDir };
}

function lockPath(dir: string): string {
  return path.join(dir, 'graft', 'children', '_workspace', '.cache', 'aiw-build.lock');
}

async function waitUntilGone(p: string, timeoutMs = 15000): Promise<boolean> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (!existsSync(p)) return true;
    await new Promise((r) => setTimeout(r, 50));
  }
  return !existsSync(p);
}

describe('graft-index.sh build --background', () => {
  it('prints nothing and exits 0 when the lock is already held', () => {
    const fx = createFixture();
    try {
      mkdirSync(lockPath(fx.dir), { recursive: true });
      const { code, stdout } = runScript(fx.scriptPath, ['build', '--background'], fx.dir, {
        PATH: `${fx.binDir}:${process.env.PATH}`,
      });
      expect(code).toBe(0);
      expect(stdout).toBe('');
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('prints nothing and exits 0 under GRAFT_SKIP_BUILD=1, without touching the lock', () => {
    const fx = createFixture();
    try {
      const { code, stdout } = runScript(fx.scriptPath, ['build', '--background'], fx.dir, {
        GRAFT_SKIP_BUILD: '1',
        PATH: `${fx.binDir}:${process.env.PATH}`,
      });
      expect(code).toBe(0);
      expect(stdout).toBe('');
      expect(existsSync(lockPath(fx.dir))).toBe(false);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('removes a lock older than 30 minutes, starts the build, and releases the lock when it finishes', async () => {
    const fx = createFixture();
    try {
      mkdirSync(lockPath(fx.dir), { recursive: true });
      const stale = new Date(Date.now() - 40 * 60 * 1000);
      utimesSync(lockPath(fx.dir), stale, stale);

      const { code, stdout } = runScript(fx.scriptPath, ['build', '--background'], fx.dir, {
        PATH: `${fx.binDir}:${process.env.PATH}`,
      });
      expect(code).toBe(0);
      expect(stdout.trim()).toBe('graft: rebuilding index in the background');

      expect(await waitUntilGone(lockPath(fx.dir))).toBe(true);
      // The backgrounded build ran for real (against the stub npx) — proof it
      // got past lock acquisition and into cmd_build, not just a no-op.
      expect(
        existsSync(path.join(fx.dir, 'graft', 'children', '_workspace', '.cache', 'aiw-only-dirs.txt')),
      ).toBe(true);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });
});

describe('graft-index.sh nodes --background', () => {
  it('prints nothing and exits 0 under GRAFT_SKIP_BUILD=1', () => {
    const fx = createFixture();
    try {
      const { code, stdout } = runScript(fx.scriptPath, ['nodes', '--background'], fx.dir, {
        GRAFT_SKIP_BUILD: '1',
      });
      expect(code).toBe(0);
      expect(stdout).toBe('');
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });
});

describe('graft-index.sh build (stats refresh)', () => {
  it('writes aiw-only-dirs.txt for the built selection', () => {
    const fx = createFixture({ withStateJs: true });
    try {
      runScript(fx.scriptPath, ['build'], fx.dir, { PATH: `${fx.binDir}:${process.env.PATH}` });
      const onlyDirs = readFileSync(
        path.join(fx.dir, 'graft', 'children', '_workspace', '.cache', 'aiw-only-dirs.txt'),
        'utf-8',
      )
        .split('\n')
        .filter(Boolean);
      expect(onlyDirs).toContain('repos/repo-a');
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('refreshes stats.json with nodeCount/edgeCount/languages from the child wiring.json', () => {
    const fx = createFixture({ withStateJs: true });
    try {
      const { code } = runScript(fx.scriptPath, ['build'], fx.dir, {
        PATH: `${fx.binDir}:${process.env.PATH}`,
      });
      expect(code).toBe(0);

      const stats = JSON.parse(
        readFileSync(
          path.join(fx.dir, 'graft', 'children', '_workspace', '.cache', 'stats.json'),
          'utf-8',
        ),
      );
      expect(stats.nodeCount).toBe(42);
      expect(stats.edgeCount).toBe(7);
      expect(stats.totalCount).toBe(42);
      expect(stats.languages).toEqual(['typescript']);
      expect(stats.dirty).toBe(false);
      expect(typeof stats.syncedAt).toBe('string');
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });

  it('skips the stats refresh without failing the build when the graft package is absent', () => {
    const fx = createFixture(); // no withStateJs
    try {
      const { code } = runScript(fx.scriptPath, ['build'], fx.dir, {
        PATH: `${fx.binDir}:${process.env.PATH}`,
      });
      expect(code).toBe(0);
      expect(
        existsSync(path.join(fx.dir, 'graft', 'children', '_workspace', '.cache', 'stats.json')),
      ).toBe(false);
    } finally {
      rmSync(fx.dir, { recursive: true, force: true });
    }
  });
});
