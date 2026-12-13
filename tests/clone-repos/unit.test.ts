import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { execaSync } from 'execa';
import { existsSync, mkdirSync, rmSync, writeFileSync } from 'fs';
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
    export ORG_NAME=acme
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

  it('skips the browser when no GitHub org is configured', () => {
    const stdout = sourceAndRun(`
      export GH_AVAILABLE=true
      export ORG_NAME=''
      echo "y" | clone_additional_repos "interactive"
    `);
    expect(stdout).toContain('GITHUB_ORG is not set');
    expect(stdout).not.toContain('Clone Repositories');
  });

  it('exits early when user declines', () => {
    const stdout = sourceAndRun(`
      export GH_AVAILABLE=true
      echo "n" | clone_additional_repos "interactive"
    `);
    // Should have shown the prompt but not proceeded to fetch
    expect(stdout).toContain('Clone Repositories');
    expect(stdout).toContain('acme');
    expect(stdout).not.toContain('Fetching repository list');
  });
});

// ─── resolve_github_org ─────────────────────────────────────────────────────

describe('resolve_github_org', () => {
  const GITHUB_UTILS = join(__dirname, '..', '..', 'scripts', 'setup', '_github-utils.sh');
  const ENV_UTILS = join(__dirname, '..', '..', 'scripts', 'setup', '_env-utils.sh');
  let tmpDir: string;

  beforeEach(() => {
    tmpDir = join(tmpdir(), `org-test-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
    mkdirSync(tmpDir, { recursive: true });
  });

  afterEach(() => {
    rmSync(tmpDir, { recursive: true, force: true });
  });

  function run(body: string): string {
    const script = `
      unset GITHUB_ORG
      WORKSPACE="${tmpDir}"; GH_AVAILABLE=false; ORG_NAME=""
      BOLD='' DIM='' RESET=''
      info()  { echo "INFO: $*"; }
      warn()  { echo "WARN: $*"; }
      ok()    { echo "OK: $*"; }
      source "${ENV_UTILS}"
      source "${GITHUB_UTILS}"
      ${body}
    `;
    return execaSync('bash', ['-c', script], { timeout: 15_000, stdin: 'ignore' }).stdout;
  }

  it('leaves ORG_NAME empty and warns when nothing is configured', () => {
    const out = run('resolve_github_org defaults; echo "ORG=[$ORG_NAME]"');
    expect(out).toContain('ORG=[]');
    expect(out).toContain('GITHUB_ORG is not set');
  });

  it('reads GITHUB_ORG from .env', () => {
    writeFileSync(join(tmpDir, '.env'), 'GITHUB_ORG=my-org\n');
    const out = run('resolve_github_org defaults; echo "ORG=[$ORG_NAME]"');
    expect(out).toContain('ORG=[my-org]');
  });

  it('prefers GITHUB_ORG from the environment over .env', () => {
    writeFileSync(join(tmpDir, '.env'), 'GITHUB_ORG=from-file\n');
    const out = run('GITHUB_ORG=from-env resolve_github_org defaults; echo "ORG=[$ORG_NAME]"');
    expect(out).toContain('ORG=[from-env]');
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
    // Should point to the workspace root (parent of scripts/)
    expect(result.stdout).toMatch(/WORKSPACE=\/.+/);
    expect(result.stdout).not.toContain('scripts/setup');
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

// ─── Clone URL template, SB_SETUP_CLONE, clone_repo_urls ────────────────────

describe('scripted cloning', () => {
  let tmp: string;
  let ws: string;
  let remotes: string;

  /** Make a bare repo NAME.git under remotes/acme with one commit. */
  function bareRepo(name: string): string {
    const work = join(tmp, 'work', name);
    mkdirSync(work, { recursive: true });
    execaSync('git', ['init', '-q', work]);
    writeFileSync(join(work, 'README.md'), `# ${name}\n`);
    execaSync('git', ['-C', work, 'add', 'README.md']);
    execaSync('git', ['-C', work, '-c', 'user.name=t', '-c', 'user.email=t@t',
      'commit', '-qm', 'init']);
    const bare = join(remotes, 'acme', `${name}.git`);
    execaSync('git', ['clone', '-q', '--bare', work, bare]);
    return bare;
  }

  /** Source the clone script into WS (stdin closed, no gh) and run BASH. */
  function run(bash: string, env: Record<string, string> = {}): string {
    const script = `
      WORKSPACE="${ws}"; ORG_NAME=acme; GH_AVAILABLE=false
      BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
      info()  { echo "INFO: $*"; }
      warn()  { echo "WARN: $*"; }
      ok()    { echo "OK: $*"; }
      error() { echo "ERR: $*" >&2; }
      source "${SCRIPT_PATH}"
      ${bash}
    `;
    return execaSync('bash', ['-c', script], {
      timeout: 30_000,
      stdin: 'ignore',
      env: { SB_CLONE_URL_TEMPLATE: '', SB_SETUP_CLONE: '', ...env },
    }).stdout;
  }

  beforeEach(() => {
    tmp = join(tmpdir(), `clone-scripted-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
    ws = join(tmp, 'ws');
    remotes = join(tmp, 'remotes');
    mkdirSync(ws, { recursive: true });
  });

  afterEach(() => {
    rmSync(tmp, { recursive: true, force: true });
  });

  it('clone_url_for uses git@host:org/repo.git when no template is set', () => {
    expect(run('clone_url_for widget').trim()).toBe('git@github.com:acme/widget.git');
    expect(run('GITHUB_HOST=ghe.example.com; clone_url_for widget').trim())
      .toBe('git@ghe.example.com:acme/widget.git');
  });

  it('clone_url_for fills {host}, {org} and {repo} in SB_CLONE_URL_TEMPLATE', () => {
    const out = run('clone_url_for widget', {
      SB_CLONE_URL_TEMPLATE: 'https://{host}/{org}/{repo}.git?r={repo}&x',
    });
    expect(out.trim()).toBe('https://github.com/acme/widget.git?r=widget&x');
  });

  it('SB_SETUP_CLONE clones exactly the listed repos in any mode, without gh', () => {
    bareRepo('one');
    bareRepo('two');
    bareRepo('three');
    const out = run(`
      clone_additional_repos defaults
      echo "NEW=\${NEWLY_CLONED_REPOS[*]}"
    `, {
      SB_SETUP_CLONE: 'two, one',
      SB_CLONE_URL_TEMPLATE: `file://${remotes}/{org}/{repo}.git`,
    });
    expect(out).toContain('NEW=two one');
    expect(out).not.toContain('gh CLI not available');
    expect(existsSync(join(ws, 'repos', 'one', 'README.md'))).toBe(true);
    expect(existsSync(join(ws, 'repos', 'two', 'README.md'))).toBe(true);
    expect(existsSync(join(ws, 'repos', 'three'))).toBe(false);
  });

  it('SB_SETUP_CLONE skips a repo already in repos/, an excluded name and reports a failure', () => {
    bareRepo('one');
    mkdirSync(join(ws, 'repos', 'one'), { recursive: true });
    const out = run(`
      clone_additional_repos interactive
      echo "NEW=[\${NEWLY_CLONED_REPOS[*]}]"
    `, {
      SB_SETUP_CLONE: 'one,sarban,missing',
      SB_CLONE_URL_TEMPLATE: `file://${remotes}/{org}/{repo}.git`,
    });
    expect(out).toContain('one is already in repos/');
    expect(out).toContain('Not cloning sarban (excluded)');
    expect(out).toContain('missing (failed)');
    expect(out).toContain('NEW=[]');
  });

  it('SB_SETUP_CLONE needs an org when the template names {org}', () => {
    const out = run(`ORG_NAME=''; clone_additional_repos defaults; echo "NEW=[\${NEWLY_CLONED_REPOS[*]}]"`, {
      SB_SETUP_CLONE: 'one',
    });
    expect(out).toContain('GITHUB_ORG is not set');
    expect(out).toContain('NEW=[]');
  });

  it('clone_repo_urls clones each URL under its last part without .git', () => {
    bareRepo('lib-a');
    bareRepo('lib-b');
    const out = run(`
      clone_repo_urls "file://${remotes}/acme/lib-a.git" "file://${remotes}/acme/lib-b.git/" ""
      echo "NEW=\${NEWLY_CLONED_REPOS[*]}"
    `);
    expect(out).toContain('NEW=lib-a lib-b');
    expect(existsSync(join(ws, 'repos', 'lib-a', 'README.md'))).toBe(true);
    expect(existsSync(join(ws, 'repos', 'lib-b', 'README.md'))).toBe(true);
  });

  it('clone_repo_urls skips a name already in repos/ and keeps going after a failure', () => {
    bareRepo('lib-a');
    bareRepo('lib-c');
    mkdirSync(join(ws, 'repos', 'lib-a'), { recursive: true });
    const out = run(`
      clone_repo_urls "file://${remotes}/acme/lib-a.git" "file://${remotes}/acme/nope.git" \\
        "file://${remotes}/acme/lib-c.git"
      echo "RC=$? NEW=\${NEWLY_CLONED_REPOS[*]}"
    `);
    expect(out).toContain('lib-a is already in repos/');
    expect(out).toContain('nope (failed)');
    expect(out).toContain('RC=0 NEW=lib-c');
  });
});
