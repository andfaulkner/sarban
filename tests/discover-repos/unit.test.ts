import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const UTILS = path.join(REPO_ROOT, 'scripts', 'setup', '_repo-utils.sh');
const SETUP = path.join(REPO_ROOT, 'scripts', 'setup', 'setup.sh');

/**
 * Run a bash snippet that has _repo-utils.sh sourced. Returns stdout.
 */
function runBash(snippet: string, env: NodeJS.ProcessEnv = {}): string {
  const wrapped = `source "${UTILS}"
${snippet}`;
  return execFileSync('bash', ['-c', wrapped], {
    encoding: 'utf-8',
    env: { ...process.env, ...env },
  }).trimEnd();
}

/**
 * Run a bash snippet with setup.sh's discovery functions extracted.
 * setup.sh would normally do a full setup; we extract just the discovery
 * block (everything from "# ─── Phase 1: Discovery ──" up to the next
 * top-level comment) so tests can call the discover_from_* functions in
 * isolation without going through main().
 */
function runDiscovery(snippet: string, env: NodeJS.ProcessEnv = {}): string {
  // Cheap scaffolding: stub out helpers and globals that the discovery
  // block expects to inherit from the main setup.sh body.
  const scaffold = `
set -uo pipefail
SCRIPT_DIR="${path.dirname(SETUP)}"
WORKSPACE="${REPO_ROOT}"
ORG_NAME="cloudbeds"
GITHUB_HOST="github.com"
EXCLUDED_REPOS=("ai-workspace")
info()  { echo "INFO: $*"; }
warn()  { echo "WARN: $*" >&2; }
error() { echo "ERROR: $*" >&2; }
ok()    { echo "OK: $*"; }
parse_remote() {
  local url="$1"
  url="\${url#git@*:}"
  url="\${url#https://*/}"
  url="\${url%.git}"
  echo "$url"
}
`;
  // Extract from discover_from_repos_dir definition through discover_repos's
  // closing brace (before the next "# ─── Phase" comment).
  const extract = `
awk '
  /^# ─── Phase 1: Discovery/{capture=1; next}
  /^# ─── Phase 2:/{capture=0}
  capture {print}
' "${SETUP}"
`;
  const wrapped = `${scaffold}
eval "$(${extract.trim()})"
${snippet}`;
  return execFileSync('bash', ['-c', wrapped], {
    encoding: 'utf-8',
    env: { ...process.env, ...env },
  }).trimEnd();
}

describe('_repo-utils.sh: is_git_repo', () => {
  let tmp: string;
  beforeAll(() => {
    tmp = mkdtempSync(path.join(tmpdir(), 'repo-utils-'));
    mkdirSync(path.join(tmp, 'real-repo', '.git'), { recursive: true });
    mkdirSync(path.join(tmp, 'worktree-repo'), { recursive: true });
    writeFileSync(path.join(tmp, 'worktree-repo', '.git'), 'gitdir: /elsewhere\n');
    mkdirSync(path.join(tmp, 'plain-dir'), { recursive: true });
  });
  afterAll(() => rmSync(tmp, { recursive: true, force: true }));

  it('returns true for a directory with .git/', () => {
    expect(runBash(`is_git_repo "${tmp}/real-repo" && echo yes || echo no`)).toBe('yes');
  });

  it('returns true for a worktree (.git is a file)', () => {
    expect(runBash(`is_git_repo "${tmp}/worktree-repo" && echo yes || echo no`)).toBe('yes');
  });

  it('returns false for a plain directory without .git', () => {
    expect(runBash(`is_git_repo "${tmp}/plain-dir" && echo yes || echo no`)).toBe('no');
  });
});

describe('_repo-utils.sh: parse_external_row', () => {
  it('parses a repo row with leading-space-padded type', () => {
    expect(runBash(`parse_external_row $'repo\\t/abs/path'`)).toBe('repo\t/abs/path');
  });

  it('parses a wt row (type padded with spaces)', () => {
    expect(runBash(`parse_external_row $'  wt\\t/abs/path'`)).toBe('wt\t/abs/path');
  });

  it('parses a dir row (type filtering happens in caller, not parser)', () => {
    expect(runBash(`parse_external_row $' dir\\t/abs/path'`)).toBe('dir\t/abs/path');
  });

  it('treats a bare absolute path as a repo row', () => {
    expect(runBash(`parse_external_row "/abs/bare/path"`)).toBe('repo\t/abs/bare/path');
  });

  it('treats a bare ~-rooted path as a repo row (caller expands ~)', () => {
    expect(runBash(`parse_external_row "~/projects/x"`)).toBe('repo\t~/projects/x');
  });

  it('rejects empty input', () => {
    expect(runBash(`parse_external_row "" || echo REJECTED`)).toBe('REJECTED');
  });

  it('rejects comment lines', () => {
    expect(runBash(`parse_external_row "# a comment" || echo REJECTED`)).toBe('REJECTED');
  });

  it('rejects stats-header / non-path / non-typed lines', () => {
    expect(runBash(`parse_external_row "1041 repos · 27 worktrees" || echo REJECTED`)).toBe('REJECTED');
    expect(runBash(`parse_external_row "no-tab-no-slash" || echo REJECTED`)).toBe('REJECTED');
  });
});

describe('_repo-utils.sh: derive_worktree_id', () => {
  it('derives parent-wt-branch from .worktrees layout', () => {
    expect(runBash(`derive_worktree_id /a/b/mfd-common.worktrees/feat-x`))
      .toBe('mfd-common-wt-feat-x');
  });

  it('handles main as a branch name', () => {
    expect(runBash(`derive_worktree_id /a/b/mfd-common.worktrees/main`))
      .toBe('mfd-common-wt-main');
  });

  it('keeps the parent prefix for nested (slash) branch names', () => {
    expect(runBash(`derive_worktree_id /a/b/automation-hub.worktrees/desktop/electron`))
      .toBe('automation-hub-wt-desktop-electron');
  });

  it('falls back to bare basename when not under .worktrees', () => {
    const out = runBash(`derive_worktree_id /a/b/orphan-checkout 2>&1`);
    expect(out).toMatch(/orphan-checkout/);
    expect(out).toMatch(/Warning/);
  });
});

describe('_repo-utils.sh: display_path', () => {
  it('renders paths under WORKSPACE/repos/ as repos/<name>', () => {
    expect(runBash(`WORKSPACE=/a/b display_path /a/b/repos/mfd-common`))
      .toBe('repos/mfd-common');
  });

  it('renders other paths with $HOME collapsed to ~', () => {
    expect(runBash(`HOME=/home/u WORKSPACE=/a/b display_path /home/u/projects/x`))
      .toBe('~/projects/x');
  });

  it('renders paths neither in repos/ nor under HOME verbatim', () => {
    expect(runBash(`HOME=/home/u WORKSPACE=/a/b display_path /opt/repos/x`))
      .toBe('/opt/repos/x');
  });
});

describe('discover_from_external: type/include/exclude filters', () => {
  let tmp: string;
  let indexPath: string;

  beforeAll(() => {
    tmp = mkdtempSync(path.join(tmpdir(), 'external-typed-'));
    // Fixture repos to satisfy is_git_repo
    for (const sub of ['mfd-common', 'mfd-core', 'foo-app', 'mfd-common.worktrees/feat-x']) {
      const dir = path.join(tmp, sub);
      mkdirSync(path.join(dir, '.git'), { recursive: true });
      execFileSync('git', ['init', '-q', dir], { stdio: 'ignore' });
      execFileSync('git', ['-C', dir, 'remote', 'add', 'origin',
        `git@github.com:cloudbeds/${path.basename(sub)}.git`], { stdio: 'ignore' });
    }
    indexPath = path.join(tmp, 'external-repos.txt');
    writeFileSync(indexPath, [
      '4 repos · 1 worktrees',                              // stats header — silently skipped
      `repo\t${tmp}/mfd-common`,
      `repo\t${tmp}/mfd-core`,
      `repo\t${tmp}/foo-app`,
      `  wt\t${tmp}/mfd-common.worktrees/feat-x`,
      ` dir\t${tmp}/mfd-common.worktrees`,                  // dir type — filtered out by default
    ].join('\n') + '\n');
  });
  afterAll(() => rmSync(tmp, { recursive: true, force: true }));

  it('imports repo and wt rows by default; ignores dir rows', () => {
    const out = runDiscovery(`
      REPO_SOURCES=external
      REPO_EXTERNAL_FILE="${indexPath}"
      discover_repos
      for k in "\${!DIR_PATH[@]}"; do echo "$k=\${DIR_PATH[$k]}"; done | sort
    `);
    expect(out).toMatch(/mfd-common=/);
    expect(out).toMatch(/mfd-core=/);
    expect(out).toMatch(/foo-app=/);
    expect(out).toMatch(/mfd-common-wt-feat-x=/);
    expect(out).not.toMatch(/^mfd-common\.worktrees=/m);
  });

  it('skips worktrees when REPO_EXTERNAL_TYPES=repo', () => {
    const out = runDiscovery(`
      REPO_SOURCES=external
      REPO_EXTERNAL_FILE="${indexPath}"
      REPO_EXTERNAL_TYPES=repo
      discover_repos
      for k in "\${!DIR_PATH[@]}"; do echo "$k"; done | sort
    `);
    expect(out).toMatch(/mfd-common$/m);
    expect(out).not.toMatch(/mfd-common-wt-feat-x/);
  });

  it('respects REPO_EXTERNAL_INCLUDE regex', () => {
    const out = runDiscovery(`
      REPO_SOURCES=external
      REPO_EXTERNAL_FILE="${indexPath}"
      REPO_EXTERNAL_INCLUDE='/mfd-'
      REPO_EXTERNAL_TYPES=repo
      discover_repos
      for k in "\${!DIR_PATH[@]}"; do echo "$k"; done | sort
    `);
    expect(out).toMatch(/mfd-common/);
    expect(out).toMatch(/mfd-core/);
    expect(out).not.toMatch(/foo-app/);
  });

  it('respects REPO_EXTERNAL_EXCLUDE regex', () => {
    const out = runDiscovery(`
      REPO_SOURCES=external
      REPO_EXTERNAL_FILE="${indexPath}"
      REPO_EXTERNAL_EXCLUDE='foo-app'
      REPO_EXTERNAL_TYPES=repo
      discover_repos
      for k in "\${!DIR_PATH[@]}"; do echo "$k"; done | sort
    `);
    expect(out).not.toMatch(/foo-app/);
    expect(out).toMatch(/mfd-common/);
  });
});

describe('discover_from_external: bare paths and mixed format', () => {
  let tmp: string;
  let workspace: string;

  beforeAll(() => {
    tmp = mkdtempSync(path.join(tmpdir(), 'external-mixed-'));
    workspace = path.join(tmp, 'workspace');
    mkdirSync(path.join(workspace, '.claude'), { recursive: true });
    mkdirSync(path.join(workspace, 'repos'), { recursive: true });
    for (const sub of ['repo-a', 'repo-b', 'mfd-common.worktrees/feat-x']) {
      const dir = path.join(tmp, sub);
      mkdirSync(path.join(dir, '.git'), { recursive: true });
      execFileSync('git', ['init', '-q', dir], { stdio: 'ignore' });
      execFileSync('git', ['-C', dir, 'remote', 'add', 'origin',
        `git@github.com:cloudbeds/${path.basename(sub)}.git`], { stdio: 'ignore' });
    }
  });
  afterAll(() => rmSync(tmp, { recursive: true, force: true }));

  it('reads bare absolute paths, skipping comments and missing entries', () => {
    const indexPath = path.join(tmp, 'bare-paths-index.txt');
    writeFileSync(indexPath, [
      '# A comment',
      '',
      `${tmp}/repo-a`,
      `${tmp}/repo-b`,
      `${tmp}/missing-repo`,
    ].join('\n') + '\n');
    const out = runDiscovery(`
      WORKSPACE="${workspace}"
      REPO_SOURCES=external
      REPO_EXTERNAL_FILE="${indexPath}"
      discover_repos
      for k in "\${!DIR_PATH[@]}"; do echo "$k"; done | sort
    `);
    expect(out).toMatch(/repo-a/);
    expect(out).toMatch(/repo-b/);
    expect(out).not.toMatch(/missing-repo/);
  });

  it('hard-fails when REPO_SOURCES=external but REPO_EXTERNAL_FILE is unset', () => {
    const out = runDiscovery(`
      REPO_SOURCES=external
      unset REPO_EXTERNAL_FILE
      discover_repos 2>&1
      echo "DIR_PATH count: \${#DIR_PATH[@]}"
    `);
    expect(out).toMatch(/REPO_SOURCES=external requires REPO_EXTERNAL_FILE/);
    expect(out).toMatch(/DIR_PATH count: 0/);
  });

  it('soft-skips when REPO_EXTERNAL_FILE is unset but external is paired with another source', () => {
    const out = runDiscovery(`
      WORKSPACE="${workspace}"
      REPO_SOURCES=repos,external
      unset REPO_EXTERNAL_FILE
      discover_repos 2>&1
    `);
    expect(out).toMatch(/REPO_EXTERNAL_FILE not set/);
    expect(out).not.toMatch(/REPO_SOURCES=external requires/);
  });

  it('handles bare paths and typed rows in the same file', () => {
    const indexPath = path.join(tmp, 'mixed.txt');
    writeFileSync(indexPath, [
      `${tmp}/repo-a`,                                      // bare path → repo
      `repo\t${tmp}/repo-b`,                                // typed repo
      `  wt\t${tmp}/mfd-common.worktrees/feat-x`,           // typed worktree
      `# comment line`,
      `garbage line that does not parse`,
    ].join('\n') + '\n');
    const out = runDiscovery(`
      REPO_SOURCES=external
      REPO_EXTERNAL_FILE="${indexPath}"
      discover_repos
      for k in "\${!DIR_PATH[@]}"; do echo "$k=\${DIR_PATH[$k]}"; done | sort
    `);
    expect(out).toMatch(/repo-a=/);
    expect(out).toMatch(/repo-b=/);
    expect(out).toMatch(/mfd-common-wt-feat-x=/);
  });

  it('emits a clear error when external is the only source and the file is missing', () => {
    // discover_repos itself does not set -e (callers do); we just verify
    // discover_from_external printed the hard-fail message instead of the
    // softer "skipping" warning, and that DIR_PATH ends empty.
    const out = runDiscovery(`
      REPO_SOURCES=external
      REPO_EXTERNAL_FILE="/tmp/this-file-does-not-exist-$$"
      discover_repos 2>&1
      echo "DIR_PATH count: \${#DIR_PATH[@]}"
    `);
    expect(out).toMatch(/External repo index not found/);
    expect(out).not.toMatch(/skipping external source/);
    expect(out).toMatch(/DIR_PATH count: 0/);
  });

  it('soft-skips when external is paired with another source and the file is missing', () => {
    const out = runDiscovery(`
      WORKSPACE="${workspace}"
      REPO_SOURCES=repos,external
      REPO_EXTERNAL_FILE="/tmp/this-file-does-not-exist-$$"
      discover_repos 2>&1
    `);
    expect(out).toMatch(/skipping external source/);
    // Soft-skip path uses WARN level, not the multi-line ERROR with
    // "Check REPO_EXTERNAL_FILE..." that the hard-fail path emits.
    expect(out).not.toMatch(/Check REPO_EXTERNAL_FILE points/);
  });

  // Regression for the Unblocked-bot finding on PR #5: the prefix check
  // used "$WORKSPACE"* / "$HOME/.claude"* (no trailing slash), which
  // matches sibling directories like `/home/u/work-other` when WORKSPACE
  // is `/home/u/work`. The fix adds the trailing slash.
  it('does not skip workspace-sibling paths (prefix-match bug regression)', () => {
    // workspace = ${tmp}/workspace from beforeAll. Create a SIBLING dir
    // ${tmp}/workspace-other/repo-x and verify it gets imported under
    // REPO_SOURCES=external.
    const sibling = path.join(tmp, 'workspace-other', 'repo-x');
    mkdirSync(path.join(sibling, '.git'), { recursive: true });
    execFileSync('git', ['init', '-q', sibling], { stdio: 'ignore' });
    execFileSync('git', ['-C', sibling, 'remote', 'add', 'origin',
      'git@github.com:cloudbeds/repo-x.git'], { stdio: 'ignore' });
    const indexPath = path.join(tmp, 'sibling-index.txt');
    writeFileSync(indexPath, `${sibling}\n`);
    const out = runDiscovery(`
      WORKSPACE="${workspace}"
      REPO_SOURCES=external
      REPO_EXTERNAL_FILE="${indexPath}"
      discover_repos
      for k in "\${!DIR_PATH[@]}"; do echo "$k"; done
    `);
    expect(out).toMatch(/^repo-x$/m);
  });
});

describe('discover_repos: hybrid sources and basename collision', () => {
  let tmp: string;
  let workspace: string;
  let cachePath: string;

  beforeAll(() => {
    tmp = mkdtempSync(path.join(tmpdir(), 'hybrid-'));
    workspace = path.join(tmp, 'workspace');
    mkdirSync(path.join(workspace, '.claude'), { recursive: true });
    mkdirSync(path.join(workspace, 'repos'), { recursive: true });

    // Two checkouts of "shared-name": one in repos/, one in cache
    for (const place of [
      path.join(workspace, 'repos', 'shared-name'),
      path.join(tmp, 'cache-side', 'shared-name'),
      path.join(tmp, 'cache-side', 'cache-only'),
    ]) {
      mkdirSync(path.join(place, '.git'), { recursive: true });
      execFileSync('git', ['init', '-q', place], { stdio: 'ignore' });
      execFileSync('git', ['-C', place, 'remote', 'add', 'origin',
        `git@github.com:cloudbeds/${path.basename(place)}.git`], { stdio: 'ignore' });
    }

    cachePath = path.join(tmp, 'index.txt');
    writeFileSync(cachePath, [
      '2 repos · 0 worktrees',
      `repo\t${tmp}/cache-side/shared-name`,
      `repo\t${tmp}/cache-side/cache-only`,
    ].join('\n') + '\n');
  });
  afterAll(() => rmSync(tmp, { recursive: true, force: true }));

  it('repos source wins when listed first; collision warned', () => {
    const out = runDiscovery(`
      WORKSPACE="${workspace}"
      REPO_SOURCES=repos,external
      REPO_EXTERNAL_FILE="${cachePath}"
      REPO_EXTERNAL_TYPES=repo
      discover_repos 2>&1
      echo "---"
      for k in "\${!DIR_PATH[@]}"; do echo "$k=\${DIR_PATH[$k]}"; done | sort
    `);
    expect(out).toMatch(/Duplicate basename 'shared-name'/);
    expect(out).toMatch(new RegExp(`shared-name=${workspace}/repos/shared-name`));
    expect(out).toMatch(/cache-only=/);
  });

  it('external source wins when listed first', () => {
    const out = runDiscovery(`
      WORKSPACE="${workspace}"
      REPO_SOURCES=external,repos
      REPO_EXTERNAL_FILE="${cachePath}"
      REPO_EXTERNAL_TYPES=repo
      discover_repos 2>&1
      echo "---"
      for k in "\${!DIR_PATH[@]}"; do echo "$k=\${DIR_PATH[$k]}"; done | sort
    `);
    expect(out).toMatch(new RegExp(`shared-name=${tmp}/cache-side/shared-name`));
  });
});

describe('discover_repos: default mode unchanged', () => {
  let tmp: string;
  let workspace: string;

  beforeAll(() => {
    tmp = mkdtempSync(path.join(tmpdir(), 'default-mode-'));
    workspace = path.join(tmp, 'workspace');
    mkdirSync(path.join(workspace, 'repos', 'foo'), { recursive: true });
    mkdirSync(path.join(workspace, 'repos', 'bar'), { recursive: true });
    for (const r of ['foo', 'bar']) {
      execFileSync('git', ['init', '-q', path.join(workspace, 'repos', r)], { stdio: 'ignore' });
      execFileSync('git', ['-C', path.join(workspace, 'repos', r), 'remote', 'add', 'origin',
        `git@github.com:cloudbeds/${r}.git`], { stdio: 'ignore' });
    }
  });
  afterAll(() => rmSync(tmp, { recursive: true, force: true }));

  it('finds repos under repos/ when REPO_SOURCES is unset', () => {
    const out = runDiscovery(`
      WORKSPACE="${workspace}"
      unset REPO_SOURCES
      discover_repos 2>&1 >/dev/null
      for k in "\${!DIR_PATH[@]}"; do echo "$k=\${DIR_PATH[$k]}"; done | sort
    `);
    expect(out).toMatch(new RegExp(`bar=${workspace}/repos/bar`));
    expect(out).toMatch(new RegExp(`foo=${workspace}/repos/foo`));
  });

  it('skips ai-workspace via EXCLUDED_REPOS', () => {
    mkdirSync(path.join(workspace, 'repos', 'ai-workspace', '.git'), { recursive: true });
    execFileSync('git', ['init', '-q', path.join(workspace, 'repos', 'ai-workspace')], { stdio: 'ignore' });
    execFileSync('git', ['-C', path.join(workspace, 'repos', 'ai-workspace'), 'remote', 'add', 'origin',
      'git@github.com:cloudbeds/ai-workspace.git'], { stdio: 'ignore' });
    const out = runDiscovery(`
      WORKSPACE="${workspace}"
      unset REPO_SOURCES
      discover_repos 2>&1 >/dev/null
      for k in "\${!DIR_PATH[@]}"; do echo "$k"; done | sort
    `);
    expect(out).not.toMatch(/^ai-workspace$/m);
  });
});
