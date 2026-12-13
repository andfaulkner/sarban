import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync, mkdirSync, symlinkSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const SETUP = path.resolve(__dirname, '..', '..', 'scripts', 'setup');

/** Make a git repo at DIR with an origin remote under my-org. */
function gitRepo(dir: string): void {
  mkdirSync(dir, { recursive: true });
  execFileSync('git', ['init', '-q', dir], { stdio: 'ignore' });
  execFileSync('git', ['-C', dir, 'remote', 'add', 'origin',
    `git@github.com:my-org/${path.basename(dir)}.git`], { stdio: 'ignore' });
}

/**
 * Source the real libraries (each one alone sets its own defaults) with
 * WORKSPACE set, then run SNIPPET. Stdin is closed and a stub gum on PATH
 * leaves a marker, so a test fails if a selector is reached.
 */
function run(workspace: string, stubBin: string, snippet: string): string {
  const script = `
set -uo pipefail
WORKSPACE="${workspace}"
source "${SETUP}/_ui.sh"
source "${SETUP}/_repo-utils.sh"
source "${SETUP}/_deps.sh"
source "${SETUP}/_discovery.sh"
source "${SETUP}/_selection.sh"
${snippet}`;
  return execFileSync('bash', ['-c', script], {
    encoding: 'utf-8',
    stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, PATH: `${stubBin}:${process.env.PATH}`, SB_EXCLUDE_ROOTS: '' },
  }).trimEnd();
}

const LIST = 'for k in "${!DIR_PATH[@]}"; do echo "$k"; done | sort';

describe('SB_EXCLUDE_ROOTS in _record_repo', () => {
  let tmp: string;
  let workspace: string;
  let sarbanDir: string;
  let index: string;
  let stubBin: string;

  beforeAll(() => {
    tmp = mkdtempSync(path.join(tmpdir(), 'exclude-roots-'));
    workspace = path.join(tmp, 'ws');
    sarbanDir = path.join(tmp, 'sarban-dir');
    stubBin = path.join(tmp, 'bin');
    mkdirSync(stubBin);
    gitRepo(path.join(workspace, 'repos', 'a'));
    gitRepo(path.join(workspace, 'repos', 'b'));
    gitRepo(path.join(sarbanDir, 'repos', 'inside'));
    gitRepo(path.join(tmp, 'sarban-dir-other', 'sibling'));
    gitRepo(path.join(tmp, 'outside'));
    symlinkSync(sarbanDir, path.join(tmp, 'link-to-sarban'));
    index = path.join(tmp, 'index.txt');
    writeFileSync(index, [
      path.join(sarbanDir, 'repos', 'inside'),
      path.join(tmp, 'sarban-dir-other', 'sibling'),
      path.join(tmp, 'outside'),
    ].join('\n') + '\n');
  });
  afterAll(() => rmSync(tmp, { recursive: true, force: true }));

  const discover = (exclude: string | null) => run(workspace, stubBin, `
${exclude === null ? 'unset SB_EXCLUDE_ROOTS' : `SB_EXCLUDE_ROOTS=$'${exclude}'`}
REPO_SOURCES=repos,external
REPO_EXTERNAL_FILE="${index}"
discover_repos >/dev/null 2>&1
${LIST}`).split('\n');

  it('records every repo when unset (the old behaviour)', () => {
    expect(discover(null)).toEqual(['a', 'b', 'inside', 'outside', 'sibling']);
  });

  it('skips a repo inside an excluded folder, not a sibling with the same prefix', () => {
    expect(discover(sarbanDir)).toEqual(['a', 'b', 'outside', 'sibling']);
  });

  it('skips a repo equal to an excluded folder, and takes several lines', () => {
    const roots = `${path.join(workspace, 'repos', 'a')}\\n\\n${path.join(tmp, 'outside')}/`;
    expect(discover(roots)).toEqual(['b', 'inside', 'sibling']);
  });

  it('matches an excluded folder named through a symlink', () => {
    expect(discover(path.join(tmp, 'link-to-sarban'))).toEqual(['a', 'b', 'outside', 'sibling']);
  });
});

describe('SB_SETUP_SELECT in interactive_select', () => {
  let tmp: string;
  let workspace: string;
  let stubBin: string;
  let marker: string;

  beforeAll(() => {
    tmp = mkdtempSync(path.join(tmpdir(), 'setup-select-'));
    workspace = path.join(tmp, 'ws');
    stubBin = path.join(tmp, 'bin');
    marker = path.join(tmp, 'gum-ran');
    mkdirSync(stubBin);
    writeFileSync(path.join(stubBin, 'gum'), `#!/bin/sh\ntouch "${marker}"\nexit 1\n`, {
      mode: 0o755,
    });
    for (const r of ['alpha', 'beta', 'gamma']) gitRepo(path.join(workspace, 'repos', r));
  });
  afterAll(() => rmSync(tmp, { recursive: true, force: true }));

  const select = (spec: string, mode = 'interactive') => run(workspace, stubBin, `
discover_repos >/dev/null 2>&1
SB_SETUP_SELECT='${spec}' interactive_select ${mode} 2>&1
echo "SELECTED=\${SELECTED_REPOS[*]}"`);

  it('takes every candidate for all, in interactive mode, with no selector', () => {
    const out = select('all');
    expect(out).toContain('SELECTED=alpha beta gamma');
    expect(existsSync(marker)).toBe(false);
  });

  it('takes exactly the listed names in list order, once, and warns about unknown ones', () => {
    const out = select(' gamma, nope ,alpha,gamma');
    expect(out).toContain('SELECTED=gamma alpha');
    expect(out).toContain('Repo not found in any source: nope');
    expect(existsSync(marker)).toBe(false);
  });

  it('wins over the defaults mode', () => {
    expect(select('beta', 'defaults')).toContain('SELECTED=beta');
  });

  it('opens no selector in interactive mode when nothing was found', () => {
    const empty = path.join(tmp, 'empty-ws');
    mkdirSync(path.join(empty, 'repos'), { recursive: true });
    const out = run(empty, stubBin, `
unset SB_SETUP_SELECT
discover_repos >/dev/null 2>&1
interactive_select interactive 2>&1
echo "SELECTED=\${SELECTED_REPOS[*]}"`);
    expect(out).toContain('No repos found to select yet');
    expect(out).toContain('SELECTED=');
    expect(existsSync(marker)).toBe(false);
  });

  it('leaves the defaults mode as it was when unset', () => {
    const out = run(workspace, stubBin, `
unset SB_SETUP_SELECT
discover_repos >/dev/null 2>&1
interactive_select defaults >/dev/null 2>&1
echo "SELECTED=\${SELECTED_REPOS[*]}"`);
    expect(out).toBe('SELECTED=alpha beta gamma');
  });
});
