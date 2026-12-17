/**
 * scripts/setup/setup-polyrepo.sh end to end, in temp folders with a temp
 * HOME, stub claude / gh / npm / gum first on PATH, answers on stdin and no
 * terminal: a first run with --clone-url from local bare repos, --select,
 * --defaults, --clone with a URL template, repos kept in place in the folder
 * (with and without origin), a fake Sarban dir whose repos must never appear,
 * no token copied, a rerun that keeps the selection and deletes nothing, no
 * repos at all, the Claude steps through a stub, and no temp file left.
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { writeFileSync, readFileSync, existsSync, mkdirSync } from 'node:fs';
import path from 'node:path';
import {
  Sandbox,
  DISPATCHER,
  POLYREPO,
  TOKEN,
  GENERATOR_TEMPS,
  filesContaining,
  record,
} from './harness';

let sb: Sandbox;

beforeEach(() => {
  sb = new Sandbox('setup-poly-');
  // A selector must never open: gum logs its call and fails.
  sb.stub('gum', 'exit 1');
});

afterEach(() => sb.cleanup());

/** The non-empty lines of a file under the root's .claude/. */
const lines = (root: string, name: string) =>
  readFileSync(path.join(root, '.claude', name), 'utf-8').split('\n').filter(Boolean);

const selected = (root: string) => lines(root, 'selected-repos.txt');

/** Run setup-polyrepo.sh in `cwd` with --defaults --no-ai, stdin closed. */
const defaults = (cwd: string, extra: string[] = [], env: Record<string, string> = {}) =>
  sb.run(POLYREPO, ['--defaults', '--no-ai', ...extra], { cwd, env });

/** The `claude -p` calls the AI stub saw, as `<kind> <cwd>` lines. */
const aiCalls = () =>
  sb.calls().split('\n').filter((l) => l.startsWith('AI ')).map((l) => l.slice(3));

/**
 * A stub claude for the generators: for each prompt it writes the temp file
 * that generator moves into place (or the integration map) and exits 0.
 * Each `-p` call is logged as `AI <kind> <cwd>`.
 */
function claudeGenerates(): void {
  sb.stub(
    'claude',
    `[[ "$1" == "-p" ]] || exit 1
p="$2"
case "$p" in
  *"Arguments from user:"*)
    echo "AI map $PWD" >> "${sb.log}"
    mkdir -p .claude/integration-map
    echo "# Integration map" > .claude/integration-map/README.md ;;
  *".CLAUDE.md.tmp with this structure"*)
    d=$(printf '%s\\n' "$p" | sed -n 's/.*write a CLAUDE.md file to \\(.*\\)\\/\\.CLAUDE\\.md\\.tmp with.*/\\1/p')
    echo "AI claude-md $PWD $d" >> "${sb.log}"
    echo "# CLAUDE.md by the stub" > "$d/.CLAUDE.md.tmp" ;;
  *".repo-oneliners-tmp.txt"*)
    echo "AI oneliners $PWD" >> "${sb.log}"
    printf '%s\\n' "$p" | awk -F'\\t' 'NF == 2 && $2 ~ /^\\// { print $1 "\\tstub line for " $1 }' \\
      > .repo-oneliners-tmp.txt ;;
  *".repo-details-tmp.md"*)
    echo "AI details $PWD" >> "${sb.log}"
    echo "# Repository Details" > .repo-details-tmp.md ;;
  *) echo "AI other $PWD" >> "${sb.log}" ;;
esac
exit 0`,
  );
}

/**
 * Make the base file's folder a fake Sarban checkout: `sb`,
 * `scripts/sb-agents`, a repo `x` in its `repos/` (with origin), its
 * `.claude/selected-repos.txt` and `selected-repo-paths.txt`, and a `.env`
 * whose REPO_SOURCES / REPO_EXTERNAL_FILE point at another repo, `ext`.
 * Returns the folder.
 */
function fakeSarbanDir(dir = path.dirname(sb.base)): string {
  mkdirSync(path.join(dir, 'scripts'), { recursive: true });
  writeFileSync(path.join(dir, 'sb'), '#!/bin/sh\n', { mode: 0o755 });
  writeFileSync(path.join(dir, 'scripts', 'sb-agents'), '#!/bin/sh\n', { mode: 0o755 });
  const x = sb.repoAt(path.join(dir, 'repos', 'x'), sb.bareRepo('x'));
  const ext = sb.repoAt(sb.dir('elsewhere/ext'), sb.bareRepo('ext'));
  const index = path.join(sb.tmp, 'external-index.txt');
  writeFileSync(index, `${ext}\n`);
  mkdirSync(path.join(dir, '.claude'), { recursive: true });
  writeFileSync(path.join(dir, '.claude', 'selected-repos.txt'), 'x\next\n');
  writeFileSync(path.join(dir, '.claude', 'selected-repo-paths.txt'), `x\t${x}\next\t${ext}\n`);
  const base = readFileSync(sb.base, 'utf-8')
    .replace('REPO_SOURCES=repos,external', 'REPO_SOURCES=external,repos')
    .replace('REPO_EXTERNAL_FILE=/somewhere/repos.txt', `REPO_EXTERNAL_FILE=${index}`);
  writeFileSync(path.join(dir, '.env'), base);
  return dir;
}

/** Every generated context file of a polyrepo root, as one string. */
function contextText(root: string): string {
  return [
    'selected-repos.txt', 'selected-repo-paths.txt', 'local-repos.md',
    'base-branches.txt', 'repo-oneliners.txt',
  ].map((f) => readFileSync(path.join(root, '.claude', f), 'utf-8')).join('\n');
}

describe('setup-polyrepo.sh: a first run', () => {
  it('clones --clone-url repos, selects them, writes the context and the record', () => {
    const ws = sb.dir('ws');
    const alpha = sb.bareRepo('alpha');
    const beta = sb.bareRepo('beta');
    const r = defaults(ws, ['--clone-url', alpha, '--clone-url', beta, '--select', 'all']);
    expect(r.status, r.out).toBe(0);

    expect(existsSync(path.join(ws, 'repos', 'alpha', 'README.md'))).toBe(true);
    expect(selected(ws)).toEqual(['alpha', 'beta']);
    expect(lines(ws, 'selected-repo-paths.txt')).toEqual([
      `alpha\t${path.join(ws, 'repos', 'alpha')}`,
      `beta\t${path.join(ws, 'repos', 'beta')}`,
    ]);
    expect(lines(ws, 'base-branches.txt')).toEqual(['alpha\tmain', 'beta\tmain']);
    // No Claude: the one-liners come from each repo's README.
    expect(lines(ws, 'repo-oneliners.txt')).toEqual([
      'alpha\tThe alpha service.', 'beta\tThe beta service.',
    ]);
    const local = readFileSync(path.join(ws, '.claude', 'local-repos.md'), 'utf-8');
    expect(local).toContain('`sarban setup`');
    expect(local).not.toContain('./sb setup');
    expect(local).toContain('| `alpha/` |');

    // The kit: the polyrepo rule, the integration finder, a CLAUDE.md.
    expect(existsSync(path.join(ws, '.claude', 'rules', 'sarban.md'))).toBe(true);
    expect(existsSync(path.join(ws, '.claude', 'agents', 'integration-finder.md'))).toBe(true);
    expect(existsSync(path.join(ws, '.claude', 'skills', 'repo-expert', 'SKILL.md'))).toBe(true);
    expect(readFileSync(path.join(ws, 'CLAUDE.md'), 'utf-8')).toContain('polyrepo workspace');

    const rec = record(ws);
    expect(rec.type).toBe('polyrepo');
    expect(rec.root).toBe(ws);
    expect(rec.runs).toBe(1);
    expect(rec.repos).toEqual(['alpha', 'beta']);
    expect(rec.kit.groups).toEqual(
      expect.arrayContaining(['core', 'polyrepo', 'sidekick', 'pr', 'specialists']),
    );

    // No selector, no clone browser, no claude -p, no npm.
    expect(sb.calls()).not.toMatch(/^gum /m);
    expect(sb.calls()).not.toMatch(/^claude -p/m);
    expect(sb.calls()).not.toMatch(/^npm /m);
    expect(r.out).not.toContain('Browse and clone');
    expect(r.stdout).toContain(`Done: ${ws} is set up as a polyrepo workspace`);
    expect(r.stdout).toContain("'sarban git <cmd>'");
  });

  it('takes only the --select list of the repos found in repos/', () => {
    const ws = sb.dir('ws');
    for (const n of ['a', 'b', 'c']) sb.repoAt(path.join(ws, 'repos', n), sb.bareRepo(n));
    const r = defaults(ws, ['--select', 'c,a']);
    expect(r.status, r.out).toBe(0);
    expect(selected(ws)).toEqual(['a', 'c']);
    expect(record(ws).repos).toEqual(['a', 'c']);
  });

  it('selects every repo found under --defaults with no --select', () => {
    const ws = sb.dir('ws');
    for (const n of ['a', 'b']) sb.repoAt(path.join(ws, 'repos', n), sb.bareRepo(n));
    const r = defaults(ws);
    expect(r.status, r.out).toBe(0);
    expect(selected(ws)).toEqual(['a', 'b']);
  });

  it('asks nothing under --defaults: "n" answers on stdin are never read', () => {
    const ws = sb.dir('ws');
    sb.repoAt(path.join(ws, 'inplace'), sb.bareRepo('inplace'));
    const r = sb.run(POLYREPO, ['--defaults', '--no-ai'], { cwd: ws, input: 'n\n'.repeat(40) });
    expect(r.status, r.out).toBe(0);
    expect(selected(ws)).toEqual(['inplace']);
    expect(r.stderr).toContain('(default)');
  });

  it('clones --clone repos of the org through SB_CLONE_URL_TEMPLATE', () => {
    const ws = sb.dir('ws');
    sb.bareRepo('one');
    sb.bareRepo('two');
    const template = `file://${path.join(sb.tmp, 'bare')}/{repo}.git`;
    const r = defaults(ws, ['--clone', 'one,two'], { SB_CLONE_URL_TEMPLATE: template });
    expect(r.status, r.out).toBe(0);
    expect(existsSync(path.join(ws, 'repos', 'one', '.git'))).toBe(true);
    expect(selected(ws)).toEqual(['one', 'two']);
    // GITHUB_ORG was offered (polyrepo) and reused from the base file.
    expect(record(ws).settings.reused).toContain('GITHUB_ORG');
  });

  it('copies no token or other base value into the root', () => {
    const ws = sb.dir('ws');
    const r = defaults(ws, ['--clone-url', sb.bareRepo('alpha')]);
    expect(r.status, r.out).toBe(0);
    expect(filesContaining(ws, TOKEN)).toEqual([]);
    expect(filesContaining(ws, 'base.atlassian.net')).toEqual([]);
    expect(filesContaining(ws, 'base-org')).toEqual([]);
  });
});

describe('setup-polyrepo.sh: repos already in the folder', () => {
  it('uses child repos with an origin where they are, and skips one without', () => {
    const ws = sb.dir('ws');
    const inplace = sb.repoAt(path.join(ws, 'inplace'), sb.bareRepo('inplace'));
    sb.repoAt(path.join(ws, 'local-only'));
    sb.repoAt(path.join(ws, 'repos', 'cloned'), sb.bareRepo('cloned'));
    mkdirSync(path.join(ws, 'notes'));
    const r = defaults(ws);
    expect(r.status, r.out).toBe(0);

    expect(selected(ws)).toEqual(['cloned', 'inplace']);
    expect(lines(ws, 'selected-repo-paths.txt')).toContain(`inplace\t${inplace}`);
    expect(r.out).toContain('Skipped local-only/: it has no origin remote');
    expect(r.stderr).toContain('Use the 1 git repos already in this folder, where they are?');
    // Nothing moved: the repo is still where it was.
    expect(existsSync(path.join(ws, 'repos', 'inplace'))).toBe(false);
    expect(existsSync(path.join(inplace, '.git'))).toBe(true);
  });

  it('leaves them out when the answer is no, asking on stdin with no terminal', () => {
    const ws = sb.dir('ws');
    sb.repoAt(path.join(ws, 'inplace'), sb.bareRepo('inplace'));
    sb.repoAt(path.join(ws, 'repos', 'cloned'), sb.bareRepo('cloned'));
    const answers = [
      'a', //  settings: yes to all
      '', //   kit: sidekick
      '', //   kit: chains
      '', //   kit: commits and PRs
      '', //   kit: Devin
      '', //   kit: specialists
      'n', //  use the repos in this folder: no
      '', //   git URLs to clone: none
      '', //   turn hook
      'n', //  plugins
    ].join('\n') + '\n';
    const r = sb.run(POLYREPO, ['--no-ai'], { cwd: ws, input: answers });
    expect(r.status, r.out).toBe(0);
    expect(selected(ws)).toEqual(['cloned']);
    // No terminal: the selector is not opened, the defaults are used.
    expect(r.out).toContain('No terminal for the repo selector');
    expect(sb.calls()).not.toMatch(/^gum /m);
    expect(sb.calls()).not.toMatch(/^claude plugin/m);
  });
});

describe('setup-polyrepo.sh: the Sarban dir', () => {
  it("never uses the Sarban dir's repos, repo settings or repo lists", () => {
    const sarban = fakeSarbanDir();
    const ws = sb.dir('ws');
    sb.repoAt(path.join(ws, 'repos', 'mine'), sb.bareRepo('mine'));
    // The caller's environment points at the Sarban dir's sources too.
    const r = defaults(ws, ['--select', 'all'], {
      REPO_SOURCES: 'external',
      REPO_EXTERNAL_FILE: path.join(sb.tmp, 'external-index.txt'),
      SB_SETUP_BASE_ENV: path.join(sarban, '.env'),
    });
    expect(r.status, r.out).toBe(0);

    expect(selected(ws)).toEqual(['mine']);
    const text = contextText(ws);
    expect(text).not.toContain(sarban);
    expect(text).not.toContain('elsewhere');
    expect(text).not.toMatch(/^(x|ext)\t/m);
    expect(existsSync(path.join(ws, 'repos', 'x'))).toBe(false);
    expect(record(ws).repos).toEqual(['mine']);
    // The repo discovery settings were never offered or copied.
    expect(r.stderr).not.toContain('REPO_SOURCES');
    expect(r.stderr).not.toContain('REPO_EXTERNAL_FILE');
    expect(filesContaining(ws, 'external-index')).toEqual([]);
    expect(filesContaining(ws, TOKEN)).toEqual([]);
  });

  it('skips the Sarban dir when it sits in the folder as a git repo', () => {
    const ws = sb.dir('ws');
    const sarban = path.join(ws, 'my-sarban');
    sb.repoAt(sarban, sb.bareRepo('my-sarban'));
    fakeSarbanDir(sarban);
    sb.repoAt(path.join(ws, 'other'), sb.bareRepo('other'));
    const r = defaults(ws, ['--select', 'all'], { SB_SETUP_BASE_ENV: path.join(sarban, '.env') });
    expect(r.status, r.out).toBe(0);
    expect(selected(ws)).toEqual(['other']);
    expect(r.out).toContain("Skipped my-sarban/: it is Sarban's own folder");
    expect(contextText(ws)).not.toContain('my-sarban');
  });
});

describe('setup-polyrepo.sh: a rerun', () => {
  it('keeps the selection, counts the run and deletes nothing', () => {
    const ws = sb.dir('ws');
    for (const n of ['alpha', 'beta']) sb.repoAt(path.join(ws, 'repos', n), sb.bareRepo(n));
    expect(defaults(ws, ['--select', 'alpha']).status).toBe(0);
    const first = record(ws);
    writeFileSync(path.join(ws, 'notes.md'), 'mine\n');
    // The user edits a kit file and the CLAUDE.md Sarban wrote.
    const rule = path.join(ws, '.claude', 'rules', 'sarban.md');
    writeFileSync(rule, readFileSync(rule, 'utf-8') + '\nMy own rule.\n');
    writeFileSync(path.join(ws, 'CLAUDE.md'), '# My workspace\n');

    const r = sb.run(DISPATCHER, ['--defaults', '--no-ai'], { cwd: ws });
    expect(r.status, r.out).toBe(0);
    expect(r.stdout).toContain('Rerun the polyrepo workspace setup?');
    expect(selected(ws)).toEqual(['alpha']);
    const rec = record(ws);
    expect(rec.runs).toBe(2);
    expect(rec.created_at).toBe(first.created_at);
    expect(rec.type).toBe('polyrepo');
    expect(rec.repos).toEqual(['alpha']);

    // Nothing deleted, nothing the user wrote overwritten.
    expect(existsSync(path.join(ws, 'repos', 'beta', '.git'))).toBe(true);
    expect(readFileSync(path.join(ws, 'notes.md'), 'utf-8')).toBe('mine\n');
    expect(readFileSync(rule, 'utf-8')).toContain('My own rule.');
    expect(readFileSync(path.join(ws, 'CLAUDE.md'), 'utf-8')).toBe('# My workspace\n');
    expect(r.stdout).toMatch(/kept\s+\.claude\/rules\/sarban\.md/);
  });

  it('adds a repo cloned on the rerun to the kept selection', () => {
    const ws = sb.dir('ws');
    for (const n of ['alpha', 'beta']) sb.repoAt(path.join(ws, 'repos', n), sb.bareRepo(n));
    expect(defaults(ws, ['--select', 'alpha']).status).toBe(0);
    const r = sb.run(DISPATCHER, ['--defaults', '--no-ai', '--clone-url', sb.bareRepo('gamma')], {
      cwd: ws,
    });
    expect(r.status, r.out).toBe(0);
    expect(selected(ws)).toEqual(['alpha', 'gamma']);
    expect(record(ws).repos).toEqual(['alpha', 'gamma']);
  });
});

describe('setup-polyrepo.sh: no repos at all', () => {
  it('finishes, writes empty lists and the record, and says how to add repos', () => {
    const ws = sb.dir('ws');
    const r = defaults(ws);
    expect(r.status, r.out).toBe(0);
    expect(selected(ws)).toEqual([]);
    expect(lines(ws, 'selected-repo-paths.txt')).toEqual([]);
    const rec = record(ws);
    expect(rec.type).toBe('polyrepo');
    expect(rec.repos).toEqual([]);
    expect(r.stdout).toContain('No repos are selected yet');
    expect(r.stdout).toContain("'sarban setup'");
  });

  it('skips every Claude step even with claude on PATH and no --no-ai', () => {
    claudeGenerates();
    const ws = sb.dir('ws');
    const r = sb.run(POLYREPO, ['--defaults'], { cwd: ws });
    expect(r.status, r.out).toBe(0);
    expect(aiCalls()).toEqual([]);
    expect(r.out).toContain('No repos selected — skipping the Claude steps');
  });
});

describe('setup-polyrepo.sh: the Claude steps', () => {
  it('runs each generator from the root and leaves no temp file', () => {
    claudeGenerates();
    const ws = sb.dir('ws');
    sb.repoAt(path.join(ws, 'repos', 'alpha'), sb.bareRepo('alpha'));
    const withDoc = sb.repoAt(path.join(ws, 'repos', 'beta'), sb.bareRepo('beta'));
    writeFileSync(path.join(withDoc, 'CLAUDE.md'), '# beta\n');
    const r = sb.run(POLYREPO, ['--defaults'], { cwd: ws });
    expect(r.status, r.out).toBe(0);

    const calls = aiCalls();
    expect(calls).toContain(`claude-md ${ws} ${path.join(ws, 'repos', 'alpha')}`);
    expect(calls.filter((c) => c.startsWith('claude-md'))).toHaveLength(1);
    for (const kind of ['details', 'oneliners', 'map']) {
      expect(calls).toContain(`${kind} ${ws}`);
    }
    expect(readFileSync(path.join(ws, 'repos', 'alpha', 'CLAUDE.md'), 'utf-8'))
      .toContain('by the stub');
    expect(readFileSync(path.join(ws, '.claude', 'repo-details.md'), 'utf-8'))
      .toContain('Repository Details');
    expect(lines(ws, 'repo-oneliners.txt')).toEqual([
      'alpha\tstub line for alpha', 'beta\tstub line for beta',
    ]);
    expect(existsSync(path.join(ws, '.claude', 'integration-map', 'README.md'))).toBe(true);
    for (const t of GENERATOR_TEMPS) {
      expect(existsSync(path.join(ws, t)), t).toBe(false);
      expect(existsSync(path.join(ws, 'repos', 'alpha', t)), t).toBe(false);
    }
  });

  it('asks before each Claude step, and no skips it', () => {
    claudeGenerates();
    const ws = sb.dir('ws');
    sb.repoAt(path.join(ws, 'repos', 'alpha'), sb.bareRepo('alpha'));
    const answers = [
      'a', '', '', '', '', '', // settings, 5 kit groups (sidekick, chains, pr, devin, specialists)
      '', //   git URLs
      'n', //  CLAUDE.md
      'n', //  repo details
      'n', //  one-liners
      'n', //  integration map
      '', 'n', // turn hook, plugins
    ].join('\n') + '\n';
    const r = sb.run(POLYREPO, ['--select', 'all'], { cwd: ws, input: answers });
    expect(r.status, r.out).toBe(0);
    expect(r.stderr).toContain('Write a CLAUDE.md with Claude for the 1 selected repo(s)');
    expect(r.stderr).toContain('Build the integration map with Claude (it can take 10 minutes');
    expect(aiCalls()).toEqual([]);
    expect(lines(ws, 'repo-oneliners.txt')).toEqual(['alpha\tNo description available']);
  });

  it('does not run them again on a rerun when the repo list is unchanged', () => {
    claudeGenerates();
    const ws = sb.dir('ws');
    sb.repoAt(path.join(ws, 'repos', 'alpha'), sb.bareRepo('alpha'));
    expect(sb.run(POLYREPO, ['--defaults'], { cwd: ws }).status).toBe(0);
    const before = aiCalls().length;
    const r = sb.run(DISPATCHER, ['--defaults'], { cwd: ws });
    expect(r.status, r.out).toBe(0);
    expect(aiCalls().length).toBe(before);
    expect(r.out).toContain('Repo list unchanged — keeping repo-details.md');
  });

  it('removes a temp file a failed Claude step left in the root', () => {
    sb.stub(
      'claude',
      '[[ "$1" == "-p" ]] || exit 1\necho partial > .repo-details-tmp.md\n' +
        'echo partial > .repo-oneliners-tmp.txt\nexit 1',
    );
    const ws = sb.dir('ws');
    sb.repoAt(path.join(ws, 'repos', 'alpha'), sb.bareRepo('alpha'));
    const r = sb.run(POLYREPO, ['--defaults'], { cwd: ws });
    expect(r.status, r.out).toBe(0);
    for (const t of GENERATOR_TEMPS) expect(existsSync(path.join(ws, t)), t).toBe(false);
  });
});

describe('setup-project.sh into setup-polyrepo.sh', () => {
  it('sets up an empty folder from --type polyrepo, with no terminal', () => {
    const ws = sb.dir('ws');
    const r = sb.run(
      DISPATCHER,
      ['--type', 'polyrepo', '--defaults', '--no-ai', '--clone-url', sb.bareRepo('alpha'),
        '--select', 'all'],
      { cwd: ws },
    );
    expect(r.status, r.out).toBe(0);
    expect(selected(ws)).toEqual(['alpha']);
    expect(record(ws).runs).toBe(1);
    expect(sb.calls()).not.toMatch(/^gum /m);
  });
});
