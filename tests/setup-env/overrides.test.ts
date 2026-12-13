import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { execFileSync, spawnSync } from 'node:child_process';
import {
  mkdtempSync,
  rmSync,
  writeFileSync,
  readFileSync,
  existsSync,
  mkdirSync,
  utimesSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const SETUP = path.join(REPO_ROOT, 'scripts', 'setup');
const SCRIPTS = path.join(REPO_ROOT, 'scripts');

/** The new variables, cleared so a value in the caller's shell cannot leak in. */
const CLEAN_ENV: Record<string, string | undefined> = {
  SB_CODE_ROOT: undefined,
  WORKSPACE: undefined,
  CLAUDE_DIR: undefined,
  OUTPUT_FILE: undefined,
  SB_ENV_FILE: undefined,
  SB_ENV_EXAMPLE: undefined,
  SB_TMP_DIR: undefined,
  SB_SETUP_CMD: undefined,
  SB_EXCLUDE_ROOTS: undefined,
  SB_SETUP_DEFAULTS: undefined,
  SB_SETUP_SELECT: undefined,
  SB_SETUP_CLONE: undefined,
  SB_CLONE_URL_TEMPLATE: undefined,
  SB_PLUGIN_SETTINGS: undefined,
  SB_PLUGIN_SCOPE: undefined,
  SB_WORKSPACE: undefined,
  GITHUB_ORG: undefined,
};

/** process.env without the variables above, plus EXTRA. */
function env(extra: Record<string, string> = {}): NodeJS.ProcessEnv {
  const out: NodeJS.ProcessEnv = { ...process.env };
  for (const k of Object.keys(CLEAN_ENV)) delete out[k];
  return { ...out, ...extra };
}

/** Run a bash script; returns stdout, stderr and the exit status. */
function bash(
  script: string,
  opts: { input?: string; env?: Record<string, string>; cwd?: string } = {},
): { stdout: string; stderr: string; status: number } {
  const r = spawnSync('bash', ['-c', script], {
    encoding: 'utf-8',
    input: opts.input ?? '',
    env: env(opts.env),
    cwd: opts.cwd,
    timeout: 30_000,
  });
  return { stdout: r.stdout, stderr: r.stderr, status: r.status ?? -1 };
}

let tmp: string;

beforeEach(() => {
  tmp = mkdtempSync(path.join(tmpdir(), 'setup-overrides-'));
});

afterEach(() => {
  rmSync(tmp, { recursive: true, force: true });
});

const SHOW = [
  'SB_CODE_ROOT', 'WORKSPACE', 'CLAUDE_DIR', 'OUTPUT_FILE', 'SB_ENV_FILE', 'SB_ENV_EXAMPLE',
  'SB_TMP_DIR', 'SB_SETUP_CMD', 'SB_EXCLUDE_ROOTS', 'SB_PLUGIN_SETTINGS', 'SB_PLUGIN_SCOPE',
].map((v) => `echo "${v}=[\${${v}-UNSET}]"`).join('\n');
const SHOW_UNSET = ['SB_SETUP_DEFAULTS', 'SB_SETUP_SELECT', 'SB_SETUP_CLONE', 'SB_CLONE_URL_TEMPLATE']
  .map((v) => `echo "${v}=[\${${v}-UNSET}]"`).join('\n');

describe('_defaults.sh', () => {
  it('gives the old paths when nothing is set', () => {
    const { stdout } = bash(`set -u; source "${SETUP}/_defaults.sh"\n${SHOW}\n${SHOW_UNSET}`);
    const r = REPO_ROOT;
    expect(stdout.trim().split('\n')).toEqual([
      `SB_CODE_ROOT=[${r}]`,
      `WORKSPACE=[${r}]`,
      `CLAUDE_DIR=[${r}/.claude]`,
      `OUTPUT_FILE=[${r}/.claude/local-repos.md]`,
      `SB_ENV_FILE=[${r}/.env]`,
      `SB_ENV_EXAMPLE=[${r}/.env.example]`,
      `SB_TMP_DIR=[${r}/tmp]`,
      'SB_SETUP_CMD=[./sb setup]',
      'SB_EXCLUDE_ROOTS=[]',
      `SB_PLUGIN_SETTINGS=[${r}/.claude/settings.json]`,
      'SB_PLUGIN_SCOPE=[project]',
      'SB_SETUP_DEFAULTS=[UNSET]',
      'SB_SETUP_SELECT=[UNSET]',
      'SB_SETUP_CLONE=[UNSET]',
      'SB_CLONE_URL_TEMPLATE=[UNSET]',
    ]);
  });

  it('derives the root-relative paths from a caller WORKSPACE and keeps set values', () => {
    const { stdout } = bash(
      `WORKSPACE=/w; SB_TMP_DIR=/t; SB_SETUP_CMD='sarban setup'\nsource "${SETUP}/_defaults.sh"\n${SHOW}`,
    );
    expect(stdout).toContain(`SB_CODE_ROOT=[${REPO_ROOT}]`);
    expect(stdout).toContain('CLAUDE_DIR=[/w/.claude]');
    expect(stdout).toContain('OUTPUT_FILE=[/w/.claude/local-repos.md]');
    expect(stdout).toContain('SB_ENV_FILE=[/w/.env]');
    expect(stdout).toContain(`SB_ENV_EXAMPLE=[${REPO_ROOT}/.env.example]`);
    expect(stdout).toContain('SB_TMP_DIR=[/t]');
    expect(stdout).toContain('SB_SETUP_CMD=[sarban setup]');
    expect(stdout).toContain('SB_PLUGIN_SETTINGS=[/w/.claude/settings.json]');
  });

  it.each([
    '_ui.sh', '_settings.sh', '_deps.sh', '_github-utils.sh', '_discovery.sh', '_selection.sh',
    '_context.sh', '_statusline.sh', 'setup-plugins.sh', 'setup-git-credentials.sh',
  ])('%s sets the defaults when sourced alone under set -u', (file) => {
    const r = bash(`set -u; WORKSPACE=/w; source "${SETUP}/${file}"\necho "ENV=[$SB_ENV_FILE] TMP=[$SB_TMP_DIR]"`);
    expect(r.status).toBe(0);
    expect(r.stdout).toContain('ENV=[/w/.env] TMP=[/w/tmp]');
  });
});

describe('ask_yes_no', () => {
  const ask = (input: string, def: string, extra: Record<string, string> = {}) =>
    bash(`source "${SETUP}/_ui.sh"\nif ask_yes_no "Go on?" ${def}; then echo YES; else echo NO; fi`, {
      input,
      env: extra,
    });

  it.each([
    ['\n', 'y', 'YES'],
    ['\n', 'n', 'NO'],
    ['y\n', 'n', 'YES'],
    ['Yes\n', 'n', 'YES'],
    ['N\n', 'y', 'NO'],
    ['no\n', 'y', 'NO'],
    ['', 'y', 'YES'],
    ['', 'n', 'NO'],
  ])('answer %j with default %s gives %s', (input, def, want) => {
    expect(ask(input, def).stdout.trim()).toBe(want);
  });

  it('asks again after an answer that is not y or n', () => {
    const r = ask('maybe\ny\n', 'n');
    expect(r.stdout.trim()).toBe('YES');
    expect(r.stderr).toContain('Please answer y or n.');
  });

  it('shows the hint for the default on stderr only', () => {
    expect(ask('\n', 'y').stderr).toContain('Go on? [Y/n]');
    expect(ask('\n', 'n').stderr).toContain('Go on? [y/N]');
    expect(ask('\n', 'n').stdout).not.toContain('Go on?');
  });

  it('takes the default without reading when SB_SETUP_DEFAULTS=1', () => {
    const r = bash(
      `source "${SETUP}/_ui.sh"\nask_yes_no "Go on?" y && echo YES; read -r rest; echo "REST=$rest"`,
      { input: 'n\n', env: { SB_SETUP_DEFAULTS: '1' } },
    );
    expect(r.stdout).toContain('YES');
    expect(r.stdout).toContain('REST=n');
    expect(r.stderr).toContain('(default)');
  });
});

describe('ask_line', () => {
  const ask = (input: string, def: string, extra: Record<string, string> = {}) =>
    bash(`source "${SETUP}/_ui.sh"\nv=$(ask_line "Base branch" "${def}"); echo "V=[$v]"`, {
      input,
      env: extra,
    });

  it('prints the typed answer', () => {
    expect(ask('dev\n', 'main').stdout.trim()).toBe('V=[dev]');
  });

  it('gives the default on Enter and at end of input', () => {
    expect(ask('\n', 'main').stdout.trim()).toBe('V=[main]');
    expect(ask('', 'main').stdout.trim()).toBe('V=[main]');
  });

  it('shows the default in the prompt on stderr', () => {
    expect(ask('\n', 'main').stderr).toContain('Base branch [main]: ');
    expect(ask('\n', '').stderr).toContain('Base branch: ');
  });

  it('gives the default without reading when SB_SETUP_DEFAULTS=1', () => {
    expect(ask('dev\n', 'main', { SB_SETUP_DEFAULTS: '1' }).stdout.trim()).toBe('V=[main]');
  });
});

describe('SB_ENV_FILE and SB_TMP_DIR', () => {
  it('setup_env writes SB_ENV_FILE and leaves WORKSPACE/.env alone', () => {
    const ws = path.join(tmp, 'ws');
    const home = path.join(tmp, 'home');
    const bin = path.join(tmp, 'bin');
    for (const d of [ws, home, bin]) mkdirSync(d);
    writeFileSync(path.join(bin, 'gh'), '#!/bin/sh\nexit 1\n', { mode: 0o755 });
    writeFileSync(path.join(home, '.gitconfig'), '[user]\n\tname = Git Name\n\temail = g@e.x\n');
    const own = path.join(ws, '.sarban', '.env');
    mkdirSync(path.dirname(own));
    const r = bash(`
set -uo pipefail
WORKSPACE="${ws}"; SB_ENV_FILE="${own}"
info() { :; }; warn() { :; }; error() { :; }; ok() { :; }
source "${SETUP}/_env-utils.sh"
source "${SETUP}/_ui.sh"
source "${SETUP}/_settings.sh"
setup_env`, {
      input: '\n\nsam\n\n\n\n',
      env: {
        PATH: `${bin}:${process.env.PATH}`,
        HOME: home,
        GIT_CONFIG_GLOBAL: path.join(home, '.gitconfig'),
      },
    });
    expect(r.status).toBe(0);
    expect(readFileSync(own, 'utf-8')).toContain('username=sam');
    expect(existsSync(path.join(ws, '.env'))).toBe(false);
  });

  it('resolve_github_org reads GITHUB_ORG from SB_ENV_FILE', () => {
    const own = path.join(tmp, 'own.env');
    writeFileSync(own, 'GITHUB_ORG=from-own\n');
    writeFileSync(path.join(tmp, '.env'), 'GITHUB_ORG=from-workspace\n');
    const r = bash(`
WORKSPACE="${tmp}"; SB_ENV_FILE="${own}"
info() { :; }; warn() { :; }; ok() { :; }
source "${SETUP}/_env-utils.sh"
source "${SETUP}/_github-utils.sh"
resolve_github_org defaults; echo "ORG=[$ORG_NAME]"`);
    expect(r.stdout).toContain('ORG=[from-own]');
  });

  /** load_org_repo_list against a cache file under SB_TMP_DIR, with gh failing. */
  function loadFromCache(ageSeconds: number): string {
    const cacheDir = path.join(tmp, 'cache');
    const bin = path.join(tmp, 'bin');
    mkdirSync(cacheDir, { recursive: true });
    mkdirSync(bin, { recursive: true });
    writeFileSync(path.join(bin, 'gh'), '#!/bin/sh\nexit 1\n', { mode: 0o755 });
    const file = path.join(cacheDir, 'github-repos-acme.txt');
    writeFileSync(file, 'cached-repo\t2026-01-01T00:00:00Z\n');
    const t = Date.now() / 1000 - ageSeconds;
    utimesSync(file, t, t);
    return bash(`
WORKSPACE="${path.join(tmp, 'ws')}"; SB_TMP_DIR="${cacheDir}"
GH_AVAILABLE=true; ORG_NAME=acme
info() { echo "INFO: $*"; }; warn() { echo "WARN: $*"; }; ok() { :; }
source "${SETUP}/_env-utils.sh"
source "${SETUP}/_github-utils.sh"
echo "DIR=[$REPO_CACHE_DIR]"
load_org_repo_list
echo "SET=[\${!ORG_REPO_SET[*]}]"`, { env: { PATH: `${bin}:${process.env.PATH}` } }).stdout;
  }

  it('keeps the repo cache under SB_TMP_DIR and reads a fresh one by its age', () => {
    const out = loadFromCache(60);
    expect(out).toContain(`DIR=[${path.join(tmp, 'cache')}]`);
    expect(out).toContain('Using cached repo list for acme (1m old)');
    expect(out).toContain('SET=[cached-repo]');
    expect(existsSync(path.join(tmp, 'ws', 'tmp'))).toBe(false);
  });

  it('treats a cache older than ten minutes as stale', () => {
    const out = loadFromCache(3600);
    expect(out).toContain('Fetching repo list for acme');
    expect(out).toContain('Falling back to stale cache');
  });
});

describe('SB_SETUP_CMD in generated text', () => {
  const gen = (cmd: string | null) => {
    const ws = path.join(tmp, 'ws');
    mkdirSync(path.join(ws, '.claude'), { recursive: true });
    bash(`
set -uo pipefail
WORKSPACE="${ws}"; ${cmd === null ? '' : `SB_SETUP_CMD='${cmd}'`}
source "${SETUP}/_ui.sh"
source "${SETUP}/_discovery.sh"
source "${SETUP}/_selection.sh"
source "${SETUP}/_context.sh"
generate_context_file >/dev/null`);
    return readFileSync(path.join(ws, '.claude', 'local-repos.md'), 'utf-8');
  };

  it('names ./sb setup by default', () => {
    const text = gen(null);
    expect(text).toContain('> Auto-generated by `./sb setup` on');
    expect(text).toContain('> Re-run `./sb setup` to update');
  });

  it('names the caller command when set', () => {
    const text = gen('sarban setup');
    expect(text).toContain('> Auto-generated by `sarban setup` on');
    expect(text).toContain('> Re-run `sarban setup` to update');
    expect(text).not.toContain('./sb setup');
  });

  it('is used in the "run ... first" message of the generators', () => {
    const r = bash(`
WORKSPACE="${tmp}"; SB_SETUP_CMD='sarban setup'
info() { :; }; ok() { :; }; warn() { echo "WARN: $*"; }
source "${SCRIPTS}/generate-missing-claude-md.sh"
generate_missing_claude_md`, { env: { PATH: `${stubClaudeBin('exit 0')}:${process.env.PATH}` } });
    expect(r.stdout).toContain('No selected-repos.txt found — run sarban setup first');
  });
});

/** A bin folder whose claude runs BODY (sh), logging its args and folder. */
function stubClaudeBin(body: string): string {
  const bin = path.join(tmp, `bin-${Math.random().toString(36).slice(2, 8)}`);
  mkdirSync(bin);
  writeFileSync(
    path.join(bin, 'claude'),
    `#!/bin/sh\necho "$*" >> "${tmp}/claude-args.log"\npwd -P >> "${tmp}/claude-pwd.log"\n${body}\n`,
    { mode: 0o755 },
  );
  return bin;
}

describe('SB_PLUGIN_SETTINGS and SB_PLUGIN_SCOPE', () => {
  const runPlugins = (extra: string) => {
    const ws = path.join(tmp, 'ws');
    mkdirSync(path.join(ws, '.claude'), { recursive: true });
    writeFileSync(
      path.join(ws, '.claude', 'settings.json'),
      JSON.stringify({ enabledPlugins: { 'ws-plugin@claude-plugins-official': true } }),
    );
    const other = path.join(tmp, 'base-settings.json');
    writeFileSync(
      other,
      JSON.stringify({ enabledPlugins: { 'base-plugin@claude-plugins-official': true } }),
    );
    const bin = stubClaudeBin('exit 0');
    bash(`
WORKSPACE="${ws}"; ${extra.replace('OTHER', other)}
info() { :; }; warn() { :; }; ok() { :; }
source "${SETUP}/setup-plugins.sh"
setup_plugins`, { env: { PATH: `${bin}:${process.env.PATH}` } });
    return readFileSync(path.join(tmp, 'claude-args.log'), 'utf-8');
  };

  it('reads WORKSPACE/.claude/settings.json with --scope project by default', () => {
    const log = runPlugins('');
    expect(log).toContain('plugin marketplace add anthropics/claude-plugins-official --scope project');
    expect(log).toContain('plugin install ws-plugin@claude-plugins-official --scope project');
  });

  it('reads SB_PLUGIN_SETTINGS and passes SB_PLUGIN_SCOPE to every call', () => {
    const log = runPlugins('SB_PLUGIN_SETTINGS=OTHER; SB_PLUGIN_SCOPE=local');
    expect(log).toContain('plugin marketplace add anthropics/claude-plugins-official --scope local');
    expect(log).toContain('plugin install base-plugin@claude-plugins-official --scope local');
    expect(log).not.toContain('ws-plugin');
    expect(log).not.toContain('--scope project');
  });

  it('goes on under set -e when claude plugin list fails', () => {
    const ws = path.join(tmp, 'ws-list-fails');
    mkdirSync(path.join(ws, '.claude'), { recursive: true });
    writeFileSync(
      path.join(ws, '.claude', 'settings.json'),
      JSON.stringify({ enabledPlugins: { 'ws-plugin@claude-plugins-official': true } }),
    );
    const bin = stubClaudeBin('[ "$1 $2" = "plugin list" ] && exit 1; exit 0');
    rmSync(path.join(tmp, 'claude-args.log'), { force: true });
    const r = bash(`
set -e
WORKSPACE="${ws}"
info() { :; }; warn() { :; }; ok() { :; }
source "${SETUP}/setup-plugins.sh"
setup_plugins
echo AFTER`, { env: { PATH: `${bin}:${process.env.PATH}` } });
    expect(r.status, r.stderr).toBe(0);
    expect(r.stdout).toContain('AFTER');
    const log = readFileSync(path.join(tmp, 'claude-args.log'), 'utf-8');
    expect(log).toContain('plugin install ws-plugin@claude-plugins-official --scope project');
  });
});

describe('generate_claude_md_for', () => {
  const gen = (body: string) => {
    const dir = path.join(tmp, 'my-repo');
    mkdirSync(dir, { recursive: true });
    const bin = stubClaudeBin(body.replaceAll('DIR', dir));
    const r = bash(`
WORKSPACE="${tmp}"
info() { :; }; ok() { :; }; warn() { :; }
source "${SCRIPTS}/generate-missing-claude-md.sh"
generate_claude_md_for "${dir}" my-repo; echo "RC=$?"`, {
      env: { PATH: `${bin}:${process.env.PATH}` },
    });
    return { ...r, dir };
  };

  it('moves the temp file Claude wrote to CLAUDE.md', () => {
    const { stdout, dir } = gen('echo "# CLAUDE.md" > "DIR/.CLAUDE.md.tmp"');
    expect(stdout).toContain('RC=0');
    expect(readFileSync(path.join(dir, 'CLAUDE.md'), 'utf-8')).toBe('# CLAUDE.md\n');
    expect(existsSync(path.join(dir, '.CLAUDE.md.tmp'))).toBe(false);
    expect(readFileSync(path.join(tmp, 'claude-args.log'), 'utf-8'))
      .toContain(`write a CLAUDE.md file to ${dir}/.CLAUDE.md.tmp`);
  });

  it('returns 1 when Claude writes nothing', () => {
    const { stdout, dir } = gen('exit 0');
    expect(stdout).toContain('my-repo (no output)');
    expect(stdout).toContain('RC=1');
    expect(existsSync(path.join(dir, 'CLAUDE.md'))).toBe(false);
  });

  it('returns 1 and removes the temp file when Claude fails', () => {
    const { stdout, dir } = gen('echo partial > "DIR/.CLAUDE.md.tmp"; exit 3');
    expect(stdout).toContain('my-repo (failed)');
    expect(stdout).toContain('RC=1');
    expect(existsSync(path.join(dir, '.CLAUDE.md.tmp'))).toBe(false);
  });

  it('is what generate_missing_claude_md calls for each repo without one', () => {
    const ws = path.join(tmp, 'ws');
    for (const r of ['has', 'lacks']) mkdirSync(path.join(ws, 'repos', r), { recursive: true });
    writeFileSync(path.join(ws, 'repos', 'has', 'CLAUDE.md'), 'mine\n');
    mkdirSync(path.join(ws, '.claude'));
    writeFileSync(path.join(ws, '.claude', 'selected-repos.txt'), 'has\nlacks\n');
    const bin = stubClaudeBin('d=$(printf "%s" "$2" | sed -n "s/.*CLAUDE.md file to \\(.*\\)\\/.CLAUDE.md.tmp.*/\\1/p"); echo gen > "$d/.CLAUDE.md.tmp"');
    const r = bash(`
WORKSPACE="${ws}"
info() { :; }; ok() { echo "OK: $*"; }; warn() { :; }
source "${SCRIPTS}/generate-missing-claude-md.sh"
generate_missing_claude_md`, { env: { PATH: `${bin}:${process.env.PATH}` } });
    expect(r.stdout).toContain('Generated CLAUDE.md for 1 repo(s)');
    expect(readFileSync(path.join(ws, 'repos', 'has', 'CLAUDE.md'), 'utf-8')).toBe('mine\n');
    expect(readFileSync(path.join(ws, 'repos', 'lacks', 'CLAUDE.md'), 'utf-8')).toBe('gen\n');
  });
});

describe('SB_WORKSPACE', () => {
  /** A workspace with one selected repo, my-api, on branch feat-x. */
  function workspace(): string {
    const ws = path.join(tmp, 'ws');
    const repo = path.join(ws, 'repos', 'my-api');
    mkdirSync(repo, { recursive: true });
    execFileSync('git', ['init', '-q', '-b', 'feat-x', repo]);
    mkdirSync(path.join(ws, '.claude'));
    writeFileSync(path.join(ws, '.claude', 'selected-repos.txt'), 'my-api\n');
    return ws;
  }

  it('sb-git reads the selected repos of SB_WORKSPACE', () => {
    const ws = workspace();
    const r = bash(`"${SCRIPTS}/sb-git" branches`, { env: { SB_WORKSPACE: ws }, cwd: tmp });
    expect(r.status).toBe(0);
    expect(r.stdout).toMatch(/my-api\s.*feat-x/);
  });

  it('sb-git looks for the repo list in SB_WORKSPACE', () => {
    // branches reads the list in a process substitution, so its exit 1 does
    // not reach the exit status (as before SB_WORKSPACE); the message does.
    const empty = path.join(tmp, 'empty');
    mkdirSync(empty);
    const r = bash(`"${SCRIPTS}/sb-git" branches`, { env: { SB_WORKSPACE: empty } });
    expect(r.stdout.trim()).toBe('');
    expect(r.stderr).toContain(`${empty}/.claude/selected-repos.txt not found`);
  });

  it('regenerate-context runs Claude in SB_WORKSPACE and writes its repo-details.md', () => {
    const ws = workspace();
    const bin = stubClaudeBin('echo "# Repository Details" > .repo-details-tmp.md');
    const elsewhere = path.join(tmp, 'elsewhere');
    mkdirSync(elsewhere);
    const r = bash(`"${SCRIPTS}/regenerate-context.sh" --repo-details`, {
      env: { SB_WORKSPACE: ws, PATH: `${bin}:${process.env.PATH}`, HOME: tmp },
      cwd: elsewhere,
    });
    expect(r.status).toBe(0);
    expect(readFileSync(path.join(ws, '.claude', 'repo-details.md'), 'utf-8'))
      .toBe('# Repository Details\n');
    const pwd = readFileSync(path.join(tmp, 'claude-pwd.log'), 'utf-8').trim();
    expect(pwd).toBe(execFileSync('pwd', ['-P'], { cwd: ws, encoding: 'utf-8' }).trim());
    expect(readFileSync(path.join(tmp, 'claude-args.log'), 'utf-8'))
      .toContain(`my-api → ${ws}/repos/my-api`);
    expect(existsSync(path.join(elsewhere, '.repo-details-tmp.md'))).toBe(false);
  });

  it('regenerate-context stops when SB_WORKSPACE has no selected repos', () => {
    const empty = path.join(tmp, 'empty');
    mkdirSync(empty);
    const bin = stubClaudeBin('exit 0');
    const r = bash(`"${SCRIPTS}/regenerate-context.sh" --repo-details`, {
      env: { SB_WORKSPACE: empty, SB_SETUP_CMD: 'sarban setup', PATH: `${bin}:${process.env.PATH}` },
    });
    expect(r.status).toBe(1);
    expect(r.stderr).toContain('No selected-repos.txt — run');
    expect(r.stderr).toContain('sarban setup');
    expect(existsSync(path.join(tmp, 'claude-args.log'))).toBe(false);
  });
});
