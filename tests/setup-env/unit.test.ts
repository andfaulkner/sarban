import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { execFileSync } from 'node:child_process';
import {
  mkdtempSync,
  rmSync,
  writeFileSync,
  readFileSync,
  existsSync,
  statSync,
  chmodSync,
  mkdirSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const UTILS = path.join(REPO_ROOT, 'scripts', 'setup', '_env-utils.sh');
const SETUP_UI = path.join(REPO_ROOT, 'scripts', 'setup', '_ui.sh');
const SETUP_SETTINGS = path.join(REPO_ROOT, 'scripts', 'setup', '_settings.sh');

let tmp: string;

beforeEach(() => {
  tmp = mkdtempSync(path.join(tmpdir(), 'setup-env-'));
});

afterEach(() => {
  rmSync(tmp, { recursive: true, force: true });
});

function runUtils(snippet: string): string {
  return execFileSync('bash', ['-c', `source "${UTILS}"\n${snippet}`], {
    encoding: 'utf-8',
  });
}

const mode = (p: string) => statSync(p).mode & 0o777;

describe('env_set', () => {
  it('replaces the first uncommented key in place', () => {
    const f = path.join(tmp, '.env');
    writeFileSync(f, '# header\n\n# username=commented\nusername=old\nemail=x\n');
    runUtils(`env_set username new "${f}"`);
    expect(readFileSync(f, 'utf-8')).toBe(
      '# header\n\n# username=commented\nusername=new\nemail=x\n',
    );
  });

  it('appends when absent and repairs a missing trailing newline', () => {
    const f = path.join(tmp, '.env');
    writeFileSync(f, 'email=x');
    runUtils(`env_set username a "${f}"`);
    expect(readFileSync(f, 'utf-8')).toBe('email=x\nusername=a\n');
  });

  it('creates a missing file with mode 0600', () => {
    const f = path.join(tmp, '.env');
    runUtils(`env_set username a "${f}"`);
    expect(readFileSync(f, 'utf-8')).toBe('username=a\n');
    expect(mode(f)).toBe(0o600);
  });

  it('leaves an existing file mode alone', () => {
    const f = path.join(tmp, '.env');
    writeFileSync(f, 'email=x\n');
    chmodSync(f, 0o644);
    runUtils(`env_set username a "${f}"`);
    expect(mode(f)).toBe(0o644);
  });

  it('stores backslashes and $ verbatim', () => {
    const f = path.join(tmp, '.env');
    writeFileSync(f, 'username=old\n');
    runUtils(`env_set username 'a\\\\b$c' "${f}"\nenv_set other 'x\\ty$z' "${f}"`);
    expect(readFileSync(f, 'utf-8')).toBe('username=a\\\\b$c\nother=x\\ty$z\n');
  });

  it('replaces only the first of two duplicate keys', () => {
    const f = path.join(tmp, '.env');
    writeFileSync(f, 'username=one\nusername=two\n');
    runUtils(`env_set username new "${f}"`);
    expect(readFileSync(f, 'utf-8')).toBe('username=new\nusername=two\n');
  });
});

describe('env_get', () => {
  const get = (content: string | null, key = 'k') => {
    const f = path.join(tmp, '.env');
    if (content !== null) writeFileSync(f, content);
    return runUtils(`env_get ${key} "${f}"`).trimEnd();
  };

  it('returns the value', () => {
    expect(get('a=1\nk=v\n')).toBe('v');
  });

  it('strips matching double and single quotes', () => {
    expect(get('k="a b"\n')).toBe('a b');
    expect(get("k='a b'\n")).toBe('a b');
  });

  it('ignores a commented-out key', () => {
    expect(get('# k=v\n')).toBe('');
  });

  it('returns empty for a missing file', () => {
    expect(get(null)).toBe('');
  });

  it('handles whitespace around key and value', () => {
    expect(get('  k = v  \n')).toBe('v');
  });
});

describe('setup_env', () => {
  let workspace: string;
  let stubBin: string;
  let home: string;

  beforeEach(() => {
    workspace = path.join(tmp, 'ws');
    stubBin = path.join(tmp, 'bin');
    home = path.join(tmp, 'home');
    for (const d of [workspace, stubBin, home]) mkdirSync(d);
    writeFileSync(path.join(workspace, '.env.example'), 'full_name=\n');
    writeFileSync(path.join(stubBin, 'gh'), '#!/bin/sh\nexit 1\n', { mode: 0o755 });
    writeFileSync(
      path.join(home, '.gitconfig'),
      '[user]\n\tname = Git Name\n\temail = git@example.com\n',
    );
  });

  function runSetupEnv(answers: string): void {
    const script = `
set -uo pipefail
WORKSPACE="${workspace}"
BOLD="" DIM="" RESET="" CYAN="" YELLOW="" RED="" GREEN=""
info() { :; }; warn() { :; }; error() { :; }; ok() { :; }
source "${UTILS}"
eval "$(awk '/^prompt_env_value\\(\\) \\{$/,/^\\}$/' "${SETUP_UI}")"
source "${SETUP_SETTINGS}"
setup_env
`;
    execFileSync('bash', ['-c', script], {
      encoding: 'utf-8',
      input: answers,
      stdio: ['pipe', 'pipe', 'ignore'],
      env: {
        ...process.env,
        PATH: `${stubBin}:${process.env.PATH}`,
        HOME: home,
        GIT_CONFIG_GLOBAL: path.join(home, '.gitconfig'),
      },
    });
  }

  const envPath = () => path.join(workspace, '.env');

  it('creates .env with the six identity keys on a fresh workspace', () => {
    // full_name, email, username, github_username, slack_user_id, slack_webhook_url
    runSetupEnv('\n\nsam\n\n\n\n');
    expect(readFileSync(envPath(), 'utf-8')).toBe(
      [
        'full_name=Git Name',
        'email=git@example.com',
        'username=sam',
        'github_username=sam',
        'slack_user_id=',
        'slack_webhook_url=',
        '',
      ].join('\n'),
    );
    expect(mode(envPath())).toBe(0o600);
  });

  it('keeps unrelated keys, comments and current values when reconfiguring', () => {
    writeFileSync(
      envPath(),
      '# JIRA\nJIRA_API_TOKEN=secret\nfull_name=Old\nsquad_name=pay\n',
    );
    runSetupEnv('y\n\n\nsam\nnew-gh\n\n\n');
    const lines = readFileSync(envPath(), 'utf-8').split('\n');
    expect(lines.slice(0, 4)).toEqual([
      '# JIRA',
      'JIRA_API_TOKEN=secret',
      'full_name=Old',
      'squad_name=pay',
    ]);
    expect(lines).toContain('email=git@example.com');
    expect(lines).toContain('username=sam');
    expect(lines).toContain('github_username=new-gh');
  });

  it('leaves .env byte-identical when the user declines', () => {
    const original = '# JIRA\nJIRA_API_TOKEN=secret\nusername=me\n';
    writeFileSync(envPath(), original);
    runSetupEnv('n\n');
    expect(readFileSync(envPath(), 'utf-8')).toBe(original);
    expect(existsSync(envPath())).toBe(true);
  });
});
