import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync, chmodSync, existsSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const SETUP = path.join(REPO_ROOT, 'scripts', 'setup', 'setup.sh');

/**
 * Extracts setup.sh's generate_graft_index() function (the block between its
 * "Phase 8a" and "Phase 8b" markers) the same way tests/discover-repos/unit.test.ts
 * extracts the discovery functions, so it can be exercised in isolation
 * without going through main().
 */
function runGeneratGraftIndex(
  fixtureDir: string,
  snippet: string,
  env: NodeJS.ProcessEnv = {},
): { code: number; stdout: string; stderr: string } {
  const script = `
set -uo pipefail
SCRIPTS_DIR="$_FIXTURE_DIR/scripts"
WORKSPACE="$_FIXTURE_DIR"
ok()    { echo "OK: $*"; }
warn()  { echo "WARN: $*" >&2; }
eval "$(awk '
  /^# ─── Phase 8a: Build the graft code graph/{capture=1; next}
  /^# ─── Phase 8b:/{capture=0}
  capture {print}
' "$_SETUP_SH")"
${snippet}`;
  const result = spawnSync('bash', ['-c', script], {
    encoding: 'utf-8',
    env: { ...process.env, ...env, _FIXTURE_DIR: fixtureDir, _SETUP_SH: SETUP },
  });
  return { code: result.status ?? -1, stdout: result.stdout, stderr: result.stderr };
}

/**
 * Builds a fixture workspace with a stub scripts/graft-index.sh that records
 * whether (and how) it was invoked, instead of shelling out to real graft.
 */
function createFixture(): string {
  const dir = mkdtempSync(path.join(tmpdir(), 'generate-graft-index-'));
  mkdirSync(path.join(dir, 'scripts'), { recursive: true });
  const stub = path.join(dir, 'scripts', 'graft-index.sh');
  writeFileSync(
    stub,
    '#!/usr/bin/env bash\necho "invoked: $*" >> "$_FIXTURE_DIR/invocations.log"\nexit 0\n',
  );
  chmodSync(stub, 0o755);
  return dir;
}

describe('setup.sh: generate_graft_index', () => {
  let dir: string;

  beforeAll(() => {
    dir = createFixture();
  });
  afterAll(() => rmSync(dir, { recursive: true, force: true }));

  it('skips without calling graft-index.sh when GRAFT_SKIP_BUILD=1', () => {
    const { stdout } = runGeneratGraftIndex(dir, 'generate_graft_index', {
      GRAFT_SKIP_BUILD: '1',
    });
    expect(stdout).toMatch(/GRAFT_SKIP_BUILD=1/);
    expect(existsSync(path.join(dir, 'invocations.log'))).toBe(false);
  });

  it('skips without calling graft-index.sh when --no-graft was passed (SKIP_GRAFT=true)', () => {
    const { stdout } = runGeneratGraftIndex(dir, 'SKIP_GRAFT=true generate_graft_index');
    expect(stdout).toMatch(/--no-graft/);
    expect(existsSync(path.join(dir, 'invocations.log'))).toBe(false);
  });

  it('skips when the repo list is unchanged and workspace.json already exists', () => {
    mkdirSync(path.join(dir, 'graft', 'children', '_workspace'), { recursive: true });
    writeFileSync(path.join(dir, 'graft', 'children', '_workspace', 'workspace.json'), '{}');
    try {
      const { stdout } = runGeneratGraftIndex(dir, 'REPOS_LIST_CHANGED=false generate_graft_index');
      expect(stdout).toMatch(/Repo list unchanged/);
      expect(existsSync(path.join(dir, 'invocations.log'))).toBe(false);
    } finally {
      rmSync(path.join(dir, 'graft'), { recursive: true, force: true });
    }
  });

  it('calls graft-index.sh build when the repo list changed', () => {
    const { stdout } = runGeneratGraftIndex(dir, 'REPOS_LIST_CHANGED=true generate_graft_index');
    expect(stdout).toMatch(/Graft index built/);
    const log = readFileSync(path.join(dir, 'invocations.log'), 'utf-8');
    expect(log).toMatch(/invoked: build/);
  });
});
