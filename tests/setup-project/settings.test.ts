/**
 * reuse_settings, settings_get and settings_lists (scripts/setup/_settings.sh):
 * how a set-up folder reuses the base settings file without copying it.
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { spawnSync } from 'node:child_process';
import { writeFileSync, readFileSync, existsSync } from 'node:fs';
import path from 'node:path';
import { Sandbox, SETUP_DIR, REPO_ROOT, TOKEN } from './harness';

let sb: Sandbox;
let folder: string;

beforeEach(() => {
  sb = new Sandbox('setup-settings-');
  folder = path.join(sb.dir('root'), 'folder.env');
});

afterEach(() => sb.cleanup());

/** Source the libraries and run `snippet`; answers on stdin. */
function sh(snippet: string, input = '', extra: Record<string, string> = {}) {
  const script = `
set -euo pipefail
SB_CODE_ROOT="${REPO_ROOT}"
WORKSPACE="${path.dirname(folder)}"
SB_ENV_FILE="${folder}"
SB_BASE_ENV_FILE="${sb.base}"
source "${SETUP_DIR}/_ui.sh"
source "${SETUP_DIR}/_settings.sh"
${snippet}
`;
  const r = spawnSync('bash', ['-c', script], {
    encoding: 'utf-8',
    input,
    env: sb.env(extra),
    timeout: 30_000,
  });
  return { stdout: r.stdout, stderr: r.stderr, status: r.status };
}

const reuse = (type: string, input: string, extra: Record<string, string> = {}) =>
  sh(`reuse_settings "${sb.base}" "${folder}" ${type}`, input, extra);

const folderText = () => (existsSync(folder) ? readFileSync(folder, 'utf-8') : '');

/** The keys reuse_settings offers, in order, read from its prompts. */
const offered = (stderr: string) =>
  [...stderr.matchAll(/^ {2}(\S+) = /gm)].map((m) => m[1]);

describe('reuse_settings', () => {
  it('offers the base keys in .env.example order, then the others', () => {
    const r = reuse('polyrepo', '');
    expect(r.status).toBe(0);
    expect(offered(r.stderr)).toEqual([
      'full_name', 'email', 'username', 'github_username',
      'JIRA_API_TOKEN', 'JIRA_DOMAIN', 'GITHUB_ORG',
    ]);
  });

  it('yes (Enter) writes nothing', () => {
    const r = reuse('single', '\n\ny\nyes\n\n\n');
    expect(r.status).toBe(0);
    expect(existsSync(folder)).toBe(false);
  });

  it('no writes KEY= with no value', () => {
    const r = reuse('single', '\nn\n');
    expect(r.status).toBe(0);
    expect(folderText()).toBe('email=\n');
  });

  it('e writes the typed value to the folder file only', () => {
    const before = readFileSync(sb.base, 'utf-8');
    const r = reuse('single', '\n\ne\nfolder-me\n');
    expect(r.status).toBe(0);
    expect(folderText()).toBe('username=folder-me\n');
    expect(readFileSync(sb.base, 'utf-8')).toBe(before);
  });

  it('a says yes to all the rest', () => {
    const r = reuse('single', 'n\na\nn\nn\nn\n');
    expect(r.status).toBe(0);
    expect(folderText()).toBe('full_name=\n');
    expect(r.stderr).toContain('yes (yes to all)');
  });

  it('asks again after an answer it does not know', () => {
    const r = reuse('single', 'maybe\nn\n');
    expect(r.stderr).toContain('Please answer y, n, e or a.');
    expect(folderText()).toBe('full_name=\n');
  });

  it('shows a secret masked: 4 characters, … and the length', () => {
    const r = reuse('single', '');
    expect(r.stderr).toContain(`JIRA_API_TOKEN = tok-… (${TOKEN.length} characters)`);
    expect(r.stderr).not.toContain(TOKEN);
    expect(r.stdout).not.toContain(TOKEN);
  });

  it('masks every key whose name says secret', () => {
    writeFileSync(
      sb.base,
      'MY_SECRET=abcdefgh\nDB_PASSWORD=pw123456\nslack_webhook_url=https://hooks.x/y\n' +
        'API_KEY=k1234567\nPLAIN=visible\n',
    );
    const r = reuse('single', '');
    expect(r.stderr).toContain('MY_SECRET = abcd… (8 characters)');
    expect(r.stderr).toContain('DB_PASSWORD = pw12… (8 characters)');
    expect(r.stderr).toContain('slack_webhook_url = http… (17 characters)');
    expect(r.stderr).toContain('API_KEY = k123… (8 characters)');
    expect(r.stderr).toContain('PLAIN = visible');
  });

  it('never offers REPO_SOURCES or a REPO_EXTERNAL_* key', () => {
    const keys = offered(reuse('polyrepo', '').stderr);
    expect(keys).not.toContain('REPO_SOURCES');
    expect(keys.filter((k) => k.startsWith('REPO_EXTERNAL_'))).toEqual([]);
  });

  it('offers GITHUB_ORG only for polyrepo', () => {
    expect(offered(reuse('single', '').stderr)).not.toContain('GITHUB_ORG');
    expect(offered(reuse('polyrepo', '').stderr)).toContain('GITHUB_ORG');
  });

  it('does not offer a key whose base value is empty', () => {
    writeFileSync(sb.base, 'full_name=\nJIRA_DOMAIN=x.atlassian.net\n');
    expect(offered(reuse('single', '').stderr)).toEqual(['JIRA_DOMAIN']);
  });

  it('returns at once with no base file', () => {
    const r = sh(`reuse_settings "${sb.base}.missing" "${folder}" single; echo done`, 'n\n');
    expect(r.stdout.trim()).toBe('done');
    expect(r.stderr).toBe('');
    expect(existsSync(folder)).toBe(false);
  });

  it('with SB_SETUP_DEFAULTS=1 says yes to all and reads nothing', () => {
    const r = reuse('polyrepo', 'n\nn\nn\nn\nn\nn\nn\n', { SB_SETUP_DEFAULTS: '1' });
    expect(r.status).toBe(0);
    expect(existsSync(folder)).toBe(false);
    expect(r.stderr).toContain('yes (default)');
  });

  it('skips the keys a rerun already asked about', () => {
    const known = '\nfull_name\nemail\nusername\ngithub_username\nJIRA_API_TOKEN';
    const r = sh(
      `reuse_settings "${sb.base}" "${folder}" single "${known}"`,
      'n\n',
    );
    expect(offered(r.stderr)).toEqual(['JIRA_DOMAIN']);
    expect(folderText()).toBe('JIRA_DOMAIN=\n');
  });

  it('keeps an earlier folder answer on Enter, and yes removes it', () => {
    writeFileSync(folder, '# mine\nemail=own@x.dev\nusername=\n');
    const r = reuse('single', '\n\n\n');
    expect(r.stderr).toContain('now: this folder has its own value: own@x.dev; Enter keeps it');
    expect(r.stderr).toContain('now: not used in this folder; Enter keeps it');
    expect(folderText()).toBe('# mine\nemail=own@x.dev\nusername=\n');

    const r2 = reuse('single', '\ny\ny\n');
    expect(r2.status).toBe(0);
    expect(folderText()).toBe('# mine\n');
  });

  it('a keeps earlier folder answers', () => {
    writeFileSync(folder, 'username=\n');
    reuse('single', 'a\n');
    expect(folderText()).toBe('username=\n');
  });
});

describe('settings_get', () => {
  it('takes the folder file first, even an empty value, then the base file', () => {
    writeFileSync(folder, 'email=own@x.dev\nusername=\n');
    const r = sh(
      'for k in email username full_name nothing; do printf "%s=[%s]\\n" "$k" "$(settings_get "$k")"; done',
    );
    expect(r.stdout).toBe(
      'email=[own@x.dev]\nusername=[]\nfull_name=[Base Name]\nnothing=[]\n',
    );
  });

  it('reads only the folder file when there is no base file', () => {
    writeFileSync(folder, 'email=own@x.dev\n');
    const r = sh('SB_BASE_ENV_FILE=""; echo "[$(settings_get email)][$(settings_get full_name)]"');
    expect(r.stdout.trim()).toBe('[own@x.dev][]');
  });
});

describe('settings_lists', () => {
  it('derives reused, declined and own from the two files', () => {
    writeFileSync(folder, '# c\nemail=own@x.dev\nusername=\nextra=1\n');
    const r = sh(
      `settings_lists "${sb.base}" "${folder}" single
echo "R=$SB_SETTINGS_REUSED"; echo "D=$SB_SETTINGS_DECLINED"; echo "O=$SB_SETTINGS_OWN"`,
    );
    expect(r.stdout).toBe(
      'R=full_name,github_username,JIRA_API_TOKEN,JIRA_DOMAIN\n' +
        'D=username\n' +
        'O=email,extra\n',
    );
  });

  it('counts GITHUB_ORG as reused only for polyrepo', () => {
    const r = sh(`settings_lists "${sb.base}" "${folder}" polyrepo; echo "$SB_SETTINGS_REUSED"`);
    expect(r.stdout.trim().split(',')).toContain('GITHUB_ORG');
    expect(r.stdout).not.toContain('REPO_');
  });
});
