import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { execaSync } from 'execa';
import { mkdirSync, rmSync } from 'fs';
import { join } from 'path';
import { tmpdir } from 'os';

const SCRIPT_PATH = join(__dirname, '..', '..', 'scripts', 'setup', 'setup-clone-repos.sh');

/**
 * Source setup-clone-repos.sh with WORKSPACE pre-set (prevents standalone
 * entry point from firing) and run a bash snippet that calls its functions.
 */
function sourceAndRun(
  bash: string,
  opts?: { workspace?: string },
): string {
  const ws = opts?.workspace ?? '/tmp/clone-test-dummy';
  const preamble = `
    export WORKSPACE="${ws}"
    export ORG_NAME=cloudbeds
    export GH_AVAILABLE=false
    BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
    info()  { echo "INFO: $*"; }
    warn()  { echo "WARN: $*"; }
    ok()    { echo "OK: $*"; }
    error() { echo "ERR: $*" >&2; }
    source "${SCRIPT_PATH}"
  `;
  const result = execaSync('bash', ['-c', `${preamble}\n${bash}`], {
    timeout: 15_000,
  });
  return result.stdout;
}

// ─── Syntax ─────────────────────────────────────────────────────────────────

describe('script syntax', () => {
  it('passes bash -n', () => {
    execaSync('bash', ['-n', SCRIPT_PATH]);
  });
});

// ─── Constants ──────────────────────────────────────────────────────────────

describe('DEFAULT_CLONE_REPOS', () => {
  it('contains exactly the 10 expected repos', () => {
    const stdout = sourceAndRun(
      'printf "%s\\n" "${DEFAULT_CLONE_REPOS[@]}"',
    );
    expect(stdout.trim().split('\n')).toEqual([
      'mfd', 'mfd-common', 'mfd-core', 'mfd-translations',
      'mfd-common-permissions', 'mfd-docker-frontend', 'mfd-remotes',
      'mfd-modules', 'mfd-root', 'mfd-nextgen-components',
    ]);
  });
});

describe('PINNED_ADDITIONAL_REPOS', () => {
  it('contains the 3 expected pinned repos', () => {
    const stdout = sourceAndRun(
      'printf "%s\\n" "${PINNED_ADDITIONAL_REPOS[@]}"',
    );
    expect(stdout.trim().split('\n')).toEqual([
      'bookingengine-front',
      'gx-whistle-guest',
      'payment-sdk-workspaces',
    ]);
  });
});

// ─── _format_relative_time ──────────────────────────────────────────────────

describe('_format_relative_time', () => {
  function formatTime(isoDate: string): string {
    return sourceAndRun(`_format_relative_time "${isoDate}"`).trim();
  }

  // Generate ISO dates inside bash so timezone handling is consistent
  // (macOS date -jf parses as local time; generating there avoids UTC mismatch)
  function bashFormatAgo(seconds: number): string {
    return sourceAndRun(`
      past_epoch=$(($(date +%s) - ${seconds}))
      iso=$(date -jf "%s" "$past_epoch" "+%Y-%m-%dT%H:%M:%SZ")
      _format_relative_time "$iso"
    `).trim();
  }

  it('returns empty string for empty input', () => {
    expect(formatTime('')).toBe('');
  });

  it('returns empty string for "null"', () => {
    expect(formatTime('null')).toBe('');
  });

  it('returns "just now" for very recent timestamps', () => {
    expect(bashFormatAgo(10)).toBe('just now');
  });

  it('returns minutes for timestamps < 1 hour ago', () => {
    expect(bashFormatAgo(30 * 60)).toBe('30m ago');
  });

  it('returns hours for timestamps < 1 day ago', () => {
    expect(bashFormatAgo(5 * 3600)).toBe('5h ago');
  });

  it('returns days for timestamps < 1 week ago', () => {
    expect(bashFormatAgo(3 * 86400)).toBe('3d ago');
  });

  it('returns weeks for timestamps < 1 month ago', () => {
    expect(bashFormatAgo(14 * 86400)).toBe('2w ago');
  });

  it('returns months for older timestamps', () => {
    expect(bashFormatAgo(90 * 86400)).toMatch(/^\d+mo ago$/);
  });
});

// ─── clone_default_repos ────────────────────────────────────────────────────

describe('clone_default_repos', () => {
  let tmpDir: string;

  beforeEach(() => {
    tmpDir = join(tmpdir(), `clone-test-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
    mkdirSync(join(tmpDir, 'repos'), { recursive: true });
  });

  afterEach(() => {
    rmSync(tmpDir, { recursive: true, force: true });
  });

  it('reports all present when every default repo directory exists', () => {
    const defaults = [
      'mfd', 'mfd-common', 'mfd-core', 'mfd-translations',
      'mfd-common-permissions', 'mfd-docker-frontend', 'mfd-remotes',
      'mfd-modules', 'mfd-root', 'mfd-nextgen-components',
    ];
    for (const repo of defaults) {
      mkdirSync(join(tmpDir, 'repos', repo));
    }

    const stdout = sourceAndRun('clone_default_repos', { workspace: tmpDir });
    expect(stdout).toContain('All default repos already present');
  });

  it('attempts to clone only missing repos', () => {
    // Create 9 of 10 — only mfd-root is missing
    const present = [
      'mfd', 'mfd-common', 'mfd-core', 'mfd-translations',
      'mfd-common-permissions', 'mfd-docker-frontend', 'mfd-remotes',
      'mfd-modules', 'mfd-nextgen-components',
    ];
    for (const repo of present) {
      mkdirSync(join(tmpDir, 'repos', repo));
    }

    const stdout = sourceAndRun(`
      # stub git so we don't make real network calls
      git() { echo "GIT_CALLED: $@" >&2; return 1; }
      clone_default_repos
    `, { workspace: tmpDir });

    expect(stdout).toContain('Cloning 1 missing default repos');
    expect(stdout).toContain('mfd-root');
  });

  it('reports count of multiple missing repos', () => {
    // Create only 2 repos
    mkdirSync(join(tmpDir, 'repos', 'mfd'));
    mkdirSync(join(tmpDir, 'repos', 'mfd-common'));

    const stdout = sourceAndRun(`
      git() { return 1; }
      clone_default_repos
    `, { workspace: tmpDir });

    expect(stdout).toContain('Cloning 8 missing default repos');
  });

  it('tracks failures separately from successes', () => {
    // mfd-core missing → will fail because git is stubbed to fail
    mkdirSync(join(tmpDir, 'repos', 'mfd'));
    mkdirSync(join(tmpDir, 'repos', 'mfd-common'));
    mkdirSync(join(tmpDir, 'repos', 'mfd-translations'));
    mkdirSync(join(tmpDir, 'repos', 'mfd-common-permissions'));
    mkdirSync(join(tmpDir, 'repos', 'mfd-docker-frontend'));
    mkdirSync(join(tmpDir, 'repos', 'mfd-remotes'));
    mkdirSync(join(tmpDir, 'repos', 'mfd-modules'));
    mkdirSync(join(tmpDir, 'repos', 'mfd-root'));
    mkdirSync(join(tmpDir, 'repos', 'mfd-nextgen-components'));

    const stdout = sourceAndRun(`
      git() { return 1; }
      clone_default_repos
    `, { workspace: tmpDir });

    // 1 missing (mfd-core), will fail
    expect(stdout).toContain('1 failed');
  });

  it('creates the repo directory on successful clone', () => {
    const allButOne = [
      'mfd', 'mfd-common', 'mfd-translations',
      'mfd-common-permissions', 'mfd-docker-frontend', 'mfd-remotes',
      'mfd-modules', 'mfd-root', 'mfd-nextgen-components',
    ];
    for (const repo of allButOne) {
      mkdirSync(join(tmpDir, 'repos', repo));
    }

    // Stub git clone to just create the directory (simulates success)
    const stdout = sourceAndRun(`
      git() {
        # last arg is the target directory
        local target="\${@: -1}"
        mkdir -p "$target"
        return 0
      }
      clone_default_repos
    `, { workspace: tmpDir });

    expect(stdout).toContain('Cloned 1 default repos');
    expect(stdout).not.toContain('failed');
  });
});

// ─── clone_additional_repos ─────────────────────────────────────────────────

describe('clone_additional_repos', () => {
  it('returns immediately for non-interactive mode', () => {
    const stdout = sourceAndRun('clone_additional_repos "defaults"');
    expect(stdout.trim()).toBe('');
  });

  it('returns immediately for --all mode', () => {
    const stdout = sourceAndRun('clone_additional_repos "all"');
    expect(stdout.trim()).toBe('');
  });

  it('warns when gh CLI is not available', () => {
    const stdout = sourceAndRun(`
      echo "n" | clone_additional_repos "interactive"
    `);
    expect(stdout).toContain('gh CLI not available');
  });

  it('exits early when user declines', () => {
    const stdout = sourceAndRun(`
      export GH_AVAILABLE=true
      echo "n" | clone_additional_repos "interactive"
    `);
    // Should have shown the prompt but not proceeded to fetch
    expect(stdout).toContain('Additional Repositories');
    expect(stdout).not.toContain('Fetching repository list');
  });
});

// ─── Standalone bootstrap ───────────────────────────────────────────────────

describe('standalone bootstrap', () => {
  it('sets WORKSPACE from script location when not pre-set', () => {
    const result = execaSync('bash', ['-c', `
      unset WORKSPACE
      _CLONE_REPOS_STANDALONE=''
      source "${SCRIPT_PATH}"
      echo "WORKSPACE=$WORKSPACE"
    `], { timeout: 10_000 });

    expect(result.stdout).toContain('WORKSPACE=');
    // Should point to the parent of scripts/
    expect(result.stdout).toContain('cloudbeds');
  });

  it('sets GH_AVAILABLE when bootstrapping', () => {
    const result = execaSync('bash', ['-c', `
      unset WORKSPACE
      _CLONE_REPOS_STANDALONE=''
      source "${SCRIPT_PATH}"
      echo "GH_AVAILABLE=$GH_AVAILABLE"
    `], { timeout: 10_000 });

    // Will be true or false depending on whether gh is installed
    expect(result.stdout).toMatch(/GH_AVAILABLE=(true|false)/);
  });

  it('defines color helpers when bootstrapping', () => {
    const result = execaSync('bash', ['-c', `
      unset WORKSPACE
      _CLONE_REPOS_STANDALONE=''
      source "${SCRIPT_PATH}"
      echo "TYPE_INFO=$(type -t info)"
      echo "TYPE_WARN=$(type -t warn)"
      echo "TYPE_OK=$(type -t ok)"
      echo "TYPE_ERROR=$(type -t error)"
    `], { timeout: 10_000 });

    // Standalone entry point also runs, so filter to just our markers
    expect(result.stdout).toContain('TYPE_INFO=function');
    expect(result.stdout).toContain('TYPE_WARN=function');
    expect(result.stdout).toContain('TYPE_OK=function');
    expect(result.stdout).toContain('TYPE_ERROR=function');
  });
});
