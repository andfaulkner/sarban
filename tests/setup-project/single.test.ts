/**
 * scripts/setup/setup-single.sh end to end, in temp folders with a temp HOME,
 * stub claude / gh / npm first on PATH and answers on stdin: a first run, a
 * rerun, a kit file the user edited, no token copied, --defaults, the base
 * branch, CLAUDE.md through Claude, and no generator temp file left behind.
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import {
  writeFileSync,
  readFileSync,
  existsSync,
  appendFileSync,
  chmodSync,
  mkdirSync,
  statSync,
  symlinkSync,
} from 'node:fs';
import path from 'node:path';
import {
  Sandbox,
  DISPATCHER,
  SINGLE,
  REPO_ROOT,
  TOKEN,
  GENERATOR_TEMPS,
  filesContaining,
  record,
} from './harness';

let sb: Sandbox;

beforeEach(() => {
  sb = new Sandbox('setup-single-');
});

afterEach(() => {
  // A test may leave .sarban read-only; make it removable again.
  for (const d of ['repo', 'plain']) {
    const s = path.join(sb.tmp, d, '.sarban');
    if (existsSync(s)) chmodSync(s, 0o755);
  }
  sb.cleanup();
});

const folderEnv = (root: string) => readFileSync(path.join(root, '.sarban', '.env'), 'utf-8');

/** The folder file's KEY=VALUE lines, comments left out. */
const folderPairs = (root: string) =>
  folderEnv(root).split('\n').filter((l) => l && !l.startsWith('#'));

const defaults = (cwd: string, extra: string[] = []) =>
  sb.run(SINGLE, ['--defaults', '--no-ai', ...extra], { cwd });

/** A stub claude that writes `body` to the CLAUDE.md temp file and exits 0. */
function claudeWrites(body: string, extra = ''): void {
  sb.stub(
    'claude',
    `if [[ "$1" == "-p" ]]; then\n  printf '%s\\n' "${body}" > .CLAUDE.md.tmp\n${extra}\n  exit 0\nfi\nexit 1`,
  );
}

describe('setup-single.sh: a first run', () => {
  it('asks each question, writes only what differs, and records the answers', () => {
    const repo = sb.gitRepo('repo');
    const answers = [
      '', //        full_name: yes
      'e', //       email: type another value
      'me@folder.dev',
      'n', //       username: not used here
      'a', //       github_username: yes to all the rest
      '', //        base branch [main]
      'n', //       kit: sidekick
      'n', //       kit: chains
      '', //        kit: commits and PRs (yes)
      '', //        git exclude (yes)
      '', //        turn hook (yes)
      '', //        plugins (no)
    ].join('\n') + '\n';
    const r = sb.run(SINGLE, ['--no-ai'], { cwd: repo, input: answers });
    expect(r.status, r.out).toBe(0);

    // Only the typed value and the declined key are in the folder file.
    expect(folderPairs(repo)).toEqual(['email=me@folder.dev', 'username=']);
    expect(statSync(path.join(repo, '.sarban', '.env')).mode & 0o777).toBe(0o600);
    expect(r.stderr).not.toContain('GITHUB_ORG =');
    expect(r.stderr).not.toContain('REPO_SOURCES');

    const rec = record(repo);
    expect(rec.type).toBe('single');
    expect(rec.root).toBe(repo);
    expect(rec.runs).toBe(1);
    expect(rec.base_branch).toBe('main');
    expect(rec.git_exclude).toBe(true);
    expect(rec.settings.base).toBe(sb.base);
    expect(rec.settings.reused).toEqual([
      'full_name', 'github_username', 'JIRA_API_TOKEN', 'JIRA_DOMAIN',
    ]);
    expect(rec.settings.declined).toEqual(['username']);
    expect(rec.settings.own).toEqual(['email']);
    expect(rec.kit.groups).toEqual(['core', 'pr']);

    // The kit: the rule file with the base branch, the PR skills, no sidekick.
    const rule = readFileSync(path.join(repo, '.claude', 'rules', 'sarban.md'), 'utf-8');
    expect(rule).toContain('main');
    expect(rule).not.toContain('{{');
    expect(existsSync(path.join(repo, '.claude', 'skills', 'create-pr', 'SKILL.md'))).toBe(true);
    expect(existsSync(path.join(repo, '.claude', 'agents', 'sidekick.md'))).toBe(false);
    expect(r.stdout).toMatch(/installed\s+\.claude\/rules\/sarban\.md/);

    // git status stays clean: .sarban ignores itself, the kit is excluded.
    expect(sb.git(repo, 'status', '--porcelain')).toBe('');

    // The turn hook went into the temp HOME; nothing was installed with npm.
    expect(existsSync(path.join(sb.home, '.claude', 'settings.json'))).toBe(true);
    expect(sb.calls()).not.toMatch(/^npm /m);

    expect(r.stdout).toContain(`Done: ${repo} is set up as a single repo`);
    expect(r.stdout).toContain("Run 'sarban' here to open the dashboard");
  });

  it('copies no token or other base value into the root', () => {
    const repo = sb.gitRepo('repo');
    const r = defaults(repo);
    expect(r.status, r.out).toBe(0);
    expect(filesContaining(repo, TOKEN)).toEqual([]);
    expect(filesContaining(repo, 'base.atlassian.net')).toEqual([]);
    expect(folderPairs(repo)).toEqual([]);
    expect(record(repo).settings.reused).toContain('JIRA_API_TOKEN');
  });

  it('asks the identity questions when neither file has a value', () => {
    writeFileSync(sb.base, `JIRA_API_TOKEN=${TOKEN}\n`);
    const repo = sb.gitRepo('repo');
    // JIRA token: yes; full name, email: git's (Enter); username, gh username.
    const r = sb.run(SINGLE, ['--no-ai'], {
      cwd: repo,
      input: '\n\n\nsam\nsam-gh\n',
    });
    expect(r.status, r.out).toBe(0);
    const base = readFileSync(sb.base, 'utf-8');
    expect(base).toContain('full_name=Git Name');
    expect(base).toContain('email=git@example.com');
    expect(base).toContain('username=sam');
    expect(base).toContain('github_username=sam-gh');
    expect(r.stdout).toContain(`full_name saved to ${sb.base} as your default`);
    expect(folderPairs(repo)).toEqual([]);
  });

  it('saves an identity answer to the folder file when the base has the key', () => {
    writeFileSync(sb.base, 'full_name=\nemail=b@x.dev\nusername=u\ngithub_username=g\n');
    const repo = sb.gitRepo('repo');
    const r = sb.run(SINGLE, ['--no-ai'], { cwd: repo, input: '\n\n\nFolder Name\n' });
    expect(r.status, r.out).toBe(0);
    expect(folderPairs(repo)).toEqual(['full_name=Folder Name']);
    expect(readFileSync(sb.base, 'utf-8')).toContain('full_name=\n');
  });

  it('works with no base file (SB_SETUP_BASE_ENV=none)', () => {
    const repo = sb.gitRepo('repo');
    const r = sb.run(SINGLE, ['--defaults', '--no-ai'], {
      cwd: repo,
      env: { SB_SETUP_BASE_ENV: 'none' },
    });
    expect(r.status, r.out).toBe(0);
    expect(r.stdout).toContain('No base settings file');
    // Identity answers go to the folder file, from git config.
    expect(folderPairs(repo)).toEqual(['full_name=Git Name', 'email=git@example.com']);
    expect(record(repo).settings.base).toBeNull();
  });

  it('sets up a plain folder outside git, with no git exclude question', () => {
    const plain = sb.dir('plain');
    const r = sb.run(SINGLE, ['--no-ai'], { cwd: plain, input: '' });
    expect(r.status, r.out).toBe(0);
    expect(r.stderr).not.toContain('info/exclude');
    const rec = record(plain);
    expect(rec.root).toBe(plain);
    expect(rec.git_exclude).toBeUndefined();
  });
});

describe('setup-single.sh: --defaults', () => {
  it('asks nothing: stdin is never read, and it finishes with the defaults', () => {
    const repo = sb.gitRepo('repo');
    const r = sb.run(SINGLE, ['--defaults', '--no-ai'], {
      cwd: repo,
      input: 'n\nn\nn\nn\nn\nn\nn\nn\nn\nn\nn\nn\nn\nn\n',
    });
    expect(r.status, r.out).toBe(0);
    expect(folderPairs(repo)).toEqual([]);
    const rec = record(repo);
    expect(rec.kit.groups).toEqual(['core', 'sidekick', 'chains', 'pr']);
    expect(rec.git_exclude).toBe(true);
    expect(rec.base_branch).toBe('main');
    expect(r.stderr).not.toMatch(/\[[Yy]\/[Nn]\] $/m);
  });

  it('installs the chain skills and /review-pr', () => {
    const repo = sb.gitRepo('repo');
    const r = defaults(repo);
    expect(r.status, r.out).toBe(0);
    for (const skill of ['create-chain', 'feature-chain', 'review-pr']) {
      const file = path.join(repo, '.claude', 'skills', skill, 'SKILL.md');
      expect(readFileSync(file, 'utf-8'), skill).toBe(
        readFileSync(path.join(REPO_ROOT, '.claude', 'skills', skill, 'SKILL.md'), 'utf-8'),
      );
    }
    const rule = readFileSync(path.join(repo, '.claude', 'rules', 'sarban.md'), 'utf-8');
    expect(rule).toContain('sarban chain <file>');
  });

  it('skips the chains group, saying why, when the user has create-chain', () => {
    // As ./sb chain-install leaves it: a link in the user's skills folder.
    const userSkills = path.join(sb.home, '.claude', 'skills');
    mkdirSync(userSkills, { recursive: true });
    symlinkSync(path.join(REPO_ROOT, '.claude', 'skills', 'create-chain'), path.join(userSkills, 'create-chain'));
    const repo = sb.gitRepo('repo');
    const r = defaults(repo);
    expect(r.status, r.out).toBe(0);
    expect(r.stdout).toContain(`Chains skipped: ${path.join(userSkills, 'create-chain')} already gives`);
    expect(record(repo).kit.groups).toEqual(['core', 'sidekick', 'pr']);
    expect(existsSync(path.join(repo, '.claude', 'skills', 'create-chain'))).toBe(false);
    expect(existsSync(path.join(repo, '.claude', 'skills', 'review-pr', 'SKILL.md'))).toBe(true);

    // CLAUDE_CONFIG_DIR moves the user's folder: a plain folder counts too.
    const other = sb.dir('claude-config');
    mkdirSync(path.join(other, 'skills', 'create-chain'), { recursive: true });
    const repo2 = sb.gitRepo('repo2');
    const r2 = sb.run(SINGLE, ['--defaults', '--no-ai'], {
      cwd: repo2,
      env: { CLAUDE_CONFIG_DIR: other },
    });
    expect(r2.status, r2.out).toBe(0);
    expect(r2.stdout).toContain('Chains skipped');
    expect(record(repo2).kit.groups).toEqual(['core', 'sidekick', 'pr']);
  });

  it('runs with stdin closed', () => {
    const repo = sb.gitRepo('repo');
    const r = defaults(repo);
    expect(r.status, r.out).toBe(0);
    expect(existsSync(path.join(repo, '.sarban', 'setup.json'))).toBe(true);
  });
});

describe('setup-single.sh: Claude Code trust', () => {
  const trust = (folder: string) =>
    writeFileSync(
      path.join(sb.home, '.claude.json'),
      JSON.stringify({ projects: { [folder]: { hasTrustDialogAccepted: true } } }),
    );

  it('only says so when the folder is not trusted and there is no terminal', () => {
    const repo = sb.gitRepo('repo');
    const r = sb.run(SINGLE, ['--no-ai'], { cwd: repo, input: '' });
    expect(r.status, r.out).toBe(0);
    expect(r.stdout).toContain('Claude Code does not trust this folder yet');
    // Claude Code's prompt needs a terminal: it is never opened without one.
    expect(sb.calls()).not.toContain('claude /exit');
  });

  it('opens nothing with --defaults', () => {
    const repo = sb.gitRepo('repo');
    const r = defaults(repo);
    expect(r.status, r.out).toBe(0);
    expect(r.stdout).toContain('Claude Code does not trust this folder yet');
    expect(sb.calls()).not.toContain('claude /exit');
  });

  it('says a trusted folder is trusted, also when a folder above it is', () => {
    const repo = sb.gitRepo('repo');
    trust(repo);
    expect(defaults(repo).stdout).toContain('Claude Code trusts this folder');
    trust(sb.tmp);
    const r = defaults(repo);
    expect(r.stdout).toContain('Claude Code trusts this folder');
    expect(r.stdout).not.toContain('does not trust');
  });
});

describe('setup-single.sh: the base branch', () => {
  it('defaults to dev when origin/dev exists', () => {
    const origin = sb.gitRepo('origin');
    sb.git(origin, 'branch', 'dev');
    const repo = path.join(sb.tmp, 'repo');
    sb.git(sb.tmp, 'clone', '-q', origin, repo);
    const r = defaults(repo);
    expect(r.status, r.out).toBe(0);
    expect(record(repo).base_branch).toBe('dev');
    expect(readFileSync(path.join(repo, '.claude', 'rules', 'sarban.md'), 'utf-8'))
      .toContain('dev');
  });

  it('defaults to master when only master exists', () => {
    const repo = sb.gitRepo('repo', 'master');
    expect(defaults(repo).status).toBe(0);
    expect(record(repo).base_branch).toBe('master');
  });

  it('takes a typed branch', () => {
    const repo = sb.gitRepo('repo');
    // Settings: yes to all; then the branch.
    const r = sb.run(SINGLE, ['--no-ai'], { cwd: repo, input: 'a\ntrunk\n' });
    expect(r.status, r.out).toBe(0);
    expect(record(repo).base_branch).toBe('trunk');
  });
});

describe('setup-single.sh: a rerun', () => {
  it('keeps created_at, counts the run and keeps the earlier answers', () => {
    const repo = sb.gitRepo('repo');
    const first = sb.run(SINGLE, ['--no-ai'], {
      cwd: repo,
      input: 'n\na\ntrunk\nn\nn\n',
    });
    expect(first.status, first.out).toBe(0);
    const rec1 = record(repo);
    expect(rec1.kit.groups).toEqual(['core', 'pr']);

    const again = defaults(repo);
    expect(again.status, again.out).toBe(0);
    const rec2 = record(repo);
    expect(rec2.runs).toBe(2);
    expect(rec2.created_at).toBe(rec1.created_at);
    expect(rec2.base_branch).toBe('trunk');
    expect(rec2.kit.groups).toEqual(['core', 'pr']); // the skipped group stays skipped
    expect(folderPairs(repo)).toEqual(['full_name=']);
    expect(rec2.settings.declined).toEqual(['full_name']);
    expect(again.stderr).toContain('Go through the settings again? [y/N]');
    expect(again.stdout).toMatch(/current\s+\.claude\/rules\/sarban\.md/);
  });

  it('only asks about base settings that are new since, unless asked to go through all', () => {
    const repo = sb.gitRepo('repo');
    expect(defaults(repo).status).toBe(0);
    appendFileSync(sb.base, 'NEW_SETTING=fresh\n');
    // No to "go through again"; no to the new key; the rest default.
    const r = sb.run(SINGLE, ['--no-ai'], { cwd: repo, input: 'n\nn\n' });
    expect(r.status, r.out).toBe(0);
    expect(r.stderr).toContain('NEW_SETTING = fresh');
    expect(r.stderr).not.toContain('JIRA_DOMAIN =');
    expect(folderPairs(repo)).toEqual(['NEW_SETTING=']);

    // Yes to "go through again": every key is offered; yes to all removes
    // nothing the folder already has (Enter / a keep an earlier answer).
    const all = sb.run(SINGLE, ['--no-ai'], { cwd: repo, input: 'y\na\n' });
    expect(all.status, all.out).toBe(0);
    expect(all.stderr).toContain('JIRA_DOMAIN =');
    expect(folderPairs(repo)).toEqual(['NEW_SETTING=']);
  });

  it('leaves a kit file the user edited alone and lists it', () => {
    const repo = sb.gitRepo('repo');
    expect(defaults(repo).status).toBe(0);
    const rule = path.join(repo, '.claude', 'rules', 'sarban.md');
    writeFileSync(rule, '# my own rule\n');
    const skill = path.join(repo, '.claude', 'skills', 'commit', 'SKILL.md');
    const skillBefore = readFileSync(skill, 'utf-8');

    const r = defaults(repo);
    expect(r.status, r.out).toBe(0);
    expect(readFileSync(rule, 'utf-8')).toBe('# my own rule\n');
    expect(r.stdout).toMatch(/kept\s+\.claude\/rules\/sarban\.md/);
    expect(r.stdout).toContain('Left as they are (yours, or edited since Sarban wrote them):');
    expect(readFileSync(skill, 'utf-8')).toBe(skillBefore);
  });

  it('leaves a file the user had before setup alone', () => {
    const repo = sb.gitRepo('repo');
    mkdirSync(path.join(repo, '.claude', 'agents'), { recursive: true });
    const mine = path.join(repo, '.claude', 'agents', 'sidekick.md');
    writeFileSync(mine, 'my sidekick\n');
    const r = defaults(repo);
    expect(r.status, r.out).toBe(0);
    expect(readFileSync(mine, 'utf-8')).toBe('my sidekick\n');
    expect(r.stdout).toMatch(/kept\s+\.claude\/agents\/sidekick\.md/);
  });

  it('refuses a folder set up as a polyrepo workspace', () => {
    const repo = sb.gitRepo('repo');
    expect(defaults(repo).status).toBe(0);
    const rec = record(repo);
    rec.type = 'polyrepo';
    writeFileSync(path.join(repo, '.sarban', 'setup.json'), JSON.stringify(rec));
    const r = defaults(repo);
    expect(r.status).toBe(1);
    expect(r.stderr).toContain('this folder was set up as polyrepo; a rerun keeps the type');
  });
});

describe('setup-single.sh: CLAUDE.md and temp files', () => {
  it('asks, then has Claude write CLAUDE.md through its temp file', () => {
    claudeWrites('# CLAUDE.md from the stub');
    const repo = sb.gitRepo('repo');
    const r = sb.run(SINGLE, ['--defaults'], { cwd: repo });
    expect(r.status, r.out).toBe(0);
    expect(r.stderr).toContain('Write a CLAUDE.md for this repo with Claude');
    expect(readFileSync(path.join(repo, 'CLAUDE.md'), 'utf-8')).toBe('# CLAUDE.md from the stub\n');
    expect(r.stdout).toContain('CLAUDE.md            written by Claude for this repo');
    for (const t of GENERATOR_TEMPS) expect(existsSync(path.join(repo, t))).toBe(false);
  });

  it('does not ask when no is the answer, with --no-ai, or with a CLAUDE.md', () => {
    claudeWrites('# x');
    const repo = sb.gitRepo('repo');
    // Settings: yes to all; four groups (sidekick, chains, pr, devin); then no to CLAUDE.md.
    const no = sb.run(SINGLE, [], { cwd: repo, input: 'a\n\n\n\n\n\nn\n' });
    expect(no.status, no.out).toBe(0);
    expect(existsSync(path.join(repo, 'CLAUDE.md'))).toBe(false);
    expect(sb.calls()).not.toMatch(/^claude -p/m);

    const noAi = defaults(repo);
    expect(noAi.stderr).not.toContain('Write a CLAUDE.md');

    writeFileSync(path.join(repo, 'CLAUDE.md'), 'mine\n');
    const has = sb.run(SINGLE, ['--defaults'], { cwd: repo });
    expect(has.stderr).not.toContain('Write a CLAUDE.md');
    expect(readFileSync(path.join(repo, 'CLAUDE.md'), 'utf-8')).toBe('mine\n');
  });

  it('removes the generators’ temp files after a run that failed', () => {
    // Claude leaves temp files behind, then a later step (the record) fails.
    sb.stub(
      'claude',
      'if [[ "$1" == "-p" ]]; then\n' +
        '  for f in .CLAUDE.md.tmp .repo-details-tmp.md .repo-oneliners-tmp.txt; do echo x > "$f"; done\n' +
        '  chmod 555 .sarban\n' +
        '  exit 1\nfi\nexit 1',
    );
    const repo = sb.gitRepo('repo');
    const r = sb.run(SINGLE, ['--defaults'], { cwd: repo });
    expect(r.status).not.toBe(0);
    expect(r.stderr).toContain('Could not write the setup record');
    for (const t of GENERATOR_TEMPS) expect(existsSync(path.join(repo, t))).toBe(false);
  });

  it('removes them when the run is stopped (SIGTERM)', () => {
    sb.stub(
      'claude',
      'if [[ "$1" == "-p" ]]; then\n' +
        '  for f in .CLAUDE.md.tmp .repo-details-tmp.md .repo-oneliners-tmp.txt; do echo x > "$f"; done\n' +
        '  kill -TERM "$PPID"\n  exit 1\nfi\nexit 1',
    );
    const repo = sb.gitRepo('repo');
    const r = sb.run(SINGLE, ['--defaults'], { cwd: repo });
    expect(r.status).toBe(143);
    for (const t of GENERATOR_TEMPS) expect(existsSync(path.join(repo, t))).toBe(false);
  });

  it('removes a stray temp file after a run that finished', () => {
    claudeWrites('# ok', '  echo x > .repo-details-tmp.md');
    const repo = sb.gitRepo('repo');
    const r = sb.run(SINGLE, ['--defaults'], { cwd: repo });
    expect(r.status, r.out).toBe(0);
    for (const t of GENERATOR_TEMPS) expect(existsSync(path.join(repo, t))).toBe(false);
  });
});

describe('setup-single.sh: plugins', () => {
  it('installs at local scope when claude offers it, from the code root list', () => {
    sb.stub(
      'claude',
      'case "$1 $2" in\n' +
        '  "plugin install") [[ "$3" == --help ]] && echo "--scope <scope>  user, project or local"; exit 0 ;;\n' +
        '  "plugin list") exit 0 ;;\n' +
        '  "plugin marketplace") exit 0 ;;\n' +
        'esac\nexit 1',
    );
    const repo = sb.gitRepo('repo');
    // Settings: yes to all; four groups; CLAUDE.md no; exclude; hook; plugins yes.
    const r = sb.run(SINGLE, [], { cwd: repo, input: 'a\n\n\n\n\n\nn\n\n\ny\n' });
    expect(r.status, r.out).toBe(0);
    const settings = JSON.parse(readFileSync(path.join(REPO_ROOT, '.claude', 'settings.json'), 'utf-8'));
    const declared = Object.keys(settings.enabledPlugins ?? {});
    if (declared.length) {
      expect(sb.calls()).toMatch(/^claude plugin install \S+ --scope local$/m);
      expect(sb.calls()).not.toMatch(/--scope project/);
    }
  });

  it('skips the plugins with a note when claude has no local scope', () => {
    sb.stub('claude', '[[ "$1 $2 $3" == "plugin install --help" ]] && echo "--scope user|project"; exit 1');
    const repo = sb.gitRepo('repo');
    const r = sb.run(SINGLE, [], { cwd: repo, input: 'a\n\n\n\n\n\nn\n\n\ny\n' });
    expect(r.status, r.out).toBe(0);
    expect(r.stdout).toContain('This claude has no local plugin scope');
    expect(sb.calls()).not.toMatch(/^claude plugin install \S+ --scope/m);
  });
});

describe('setup-project.sh into setup-single.sh', () => {
  it('passes the answers through and records one run', () => {
    const repo = sb.gitRepo('repo');
    const r = sb.run(DISPATCHER, ['--type', 'single', '--no-ai'], { cwd: repo, input: 'a\n' });
    expect(r.status, r.out).toBe(0);
    expect(record(repo).runs).toBe(1);
    expect(filesContaining(repo, TOKEN)).toEqual([]);
  });
});
