/**
 * Shared harness for the setup-project tests: temp folders, a temp HOME, stub
 * commands first on PATH, answers on stdin, no terminal. The scripts run from
 * the real scripts/ (the code root) against a root in a temp folder.
 */
import { spawn, spawnSync } from 'node:child_process';
import {
  mkdtempSync,
  rmSync,
  writeFileSync,
  readFileSync,
  existsSync,
  mkdirSync,
  readdirSync,
  lstatSync,
  realpathSync,
  symlinkSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

export const REPO_ROOT = path.resolve(__dirname, '..', '..');
export const SETUP_DIR = path.join(REPO_ROOT, 'scripts', 'setup');
export const DISPATCHER = path.join(SETUP_DIR, 'setup-project.sh');
export const SINGLE = path.join(SETUP_DIR, 'setup-single.sh');
export const POLYREPO = path.join(SETUP_DIR, 'setup-polyrepo.sh');

/** Variables of the caller's shell that must not leak into a run. */
const CLEARED = [
  'SB_CODE_ROOT', 'WORKSPACE', 'CLAUDE_DIR', 'OUTPUT_FILE', 'SB_ENV_FILE',
  'SB_ENV_EXAMPLE', 'SB_TMP_DIR', 'SB_SETUP_CMD', 'SB_EXCLUDE_ROOTS',
  'SB_SETUP_DEFAULTS', 'SB_SETUP_SELECT', 'SB_SETUP_CLONE', 'SB_CLONE_URL_TEMPLATE',
  'SB_PLUGIN_SETTINGS', 'SB_PLUGIN_SCOPE', 'SB_WORKSPACE', 'GITHUB_ORG',
  'SB_AGENTS_ENV_FILE', 'SB_SETUP_BASE_ENV', 'SB_AGENTS_SETUP_BIN', 'SB_HELPER',
  'SB_BASE_ENV_FILE', 'CLAUDE_JOB_DIR', 'GIT_DIR', 'GIT_WORK_TREE', 'XDG_CONFIG_HOME',
  'CLAUDE_CONFIG_DIR',
];

/** A secret in the base file: it must never appear under a root after a run. */
export const TOKEN = 'tok-SECRET-0123456789abcdef';

/** The base settings file the tests reuse from: identity, a token, Jira, org
 * and repo discovery keys. */
export const BASE_ENV = [
  'full_name=Base Name',
  'email=base@example.com',
  'username=basey',
  'github_username=basey-gh',
  `JIRA_API_TOKEN=${TOKEN}`,
  'JIRA_DOMAIN=base.atlassian.net',
  'GITHUB_ORG=base-org',
  'REPO_SOURCES=repos,external',
  'REPO_EXTERNAL_FILE=/somewhere/repos.txt',
  '',
].join('\n');

/** What a script run gave back. */
export interface Run {
  stdout: string;
  stderr: string;
  status: number;
  out: string; // stdout + stderr
}

/**
 * A temp folder with a HOME, a stub bin first on PATH, a base settings file
 * (the Sarban dir's .env) and a log of every stub call.
 */
export class Sandbox {
  tmp: string;
  home: string;
  bin: string;
  base: string;
  log: string;

  constructor(prefix = 'setup-project-') {
    this.tmp = realpathSync(mkdtempSync(path.join(tmpdir(), prefix)));
    this.home = path.join(this.tmp, 'home');
    this.bin = path.join(this.tmp, 'bin');
    this.base = path.join(this.tmp, 'sarban-dir', '.env');
    this.log = path.join(this.tmp, 'calls.log');
    for (const d of [this.home, this.bin, path.dirname(this.base)]) {
      mkdirSync(d, { recursive: true });
    }
    writeFileSync(this.base, BASE_ENV);
    writeFileSync(
      path.join(this.home, '.gitconfig'),
      '[user]\n\tname = Git Name\n\temail = git@example.com\n[init]\n\tdefaultBranch = main\n',
    );
    // gh: not signed in. npm: never install anything. pinchtab: present, so
    // setup never offers to install it. claude: logs its calls and fails.
    this.stub('gh', 'exit 1');
    this.stub('npm', 'exit 1');
    this.stub('pinchtab', 'echo "pinchtab 1.0.0"');
    this.stub('claude', 'exit 1');
  }

  /** Write an executable stub `name` into the stub bin; every call is logged. */
  stub(name: string, body: string): void {
    writeFileSync(
      path.join(this.bin, name),
      `#!/usr/bin/env bash\necho "${name} $*" >> "${this.log}"\n${body}\n`,
      { mode: 0o755 },
    );
  }

  /** Every logged stub call so far, one per line. */
  calls(): string {
    return existsSync(this.log) ? readFileSync(this.log, 'utf-8') : '';
  }

  /**
   * The environment of a run: the caller's, minus the setup variables, with
   * the temp HOME, the stub bin first on PATH and every settings path in the
   * sandbox, then `extra`.
   */
  env(extra: Record<string, string> = {}): NodeJS.ProcessEnv {
    const out: NodeJS.ProcessEnv = { ...process.env };
    for (const k of CLEARED) delete out[k];
    return {
      ...out,
      HOME: this.home,
      PATH: `${this.bin}:${process.env.PATH}`,
      GIT_CONFIG_GLOBAL: path.join(this.home, '.gitconfig'),
      GIT_CONFIG_NOSYSTEM: '1',
      SB_SETUP_BASE_ENV: this.base,
      SB_AGENTS_CLAUDE_SETTINGS: path.join(this.home, '.claude', 'settings.json'),
      SBAGENTS_CONFIG_DIR: path.join(this.home, '.config', 'sarban'),
      XDG_CONFIG_HOME: path.join(this.home, '.config'),
      NO_COLOR: '1',
      ...extra,
    };
  }

  /** Run a script with bash in `cwd`, answers on stdin, no terminal. */
  run(
    script: string,
    args: string[],
    opts: { cwd: string; input?: string; env?: Record<string, string> },
  ): Run {
    const r = spawnSync('bash', [script, ...args], {
      cwd: opts.cwd,
      input: opts.input ?? '',
      encoding: 'utf-8',
      env: this.env(opts.env),
      timeout: 90_000,
    });
    const stdout = r.stdout ?? '';
    const stderr = r.stderr ?? '';
    return { stdout, stderr, status: r.status ?? -1, out: stdout + stderr };
  }

  /**
   * Run a script as `run` does, but stop it as Ctrl-C would: stdin stays open,
   * and once stderr matches `prompt` the script's process group gets SIGINT
   * and stdin is closed.
   * `before` runs just before the signal, to change the folder mid-run.
   * Resolves when the script has exited; rejects when `prompt` never shows
   * within 60 s (the script is killed then).
   */
  interrupt(
    script: string,
    args: string[],
    opts: { cwd: string; prompt: RegExp; env?: Record<string, string>; before?: () => void },
  ): Promise<Run> {
    return new Promise((resolve, reject) => {
      const child = spawn('bash', [script, ...args], {
        cwd: opts.cwd,
        env: this.env(opts.env),
        detached: true,
        stdio: ['pipe', 'pipe', 'pipe'],
      });
      let stdout = '';
      let stderr = '';
      let sent = false;
      const timer = setTimeout(() => {
        try { process.kill(-child.pid!, 'SIGKILL'); } catch { /* gone */ }
        reject(new Error(`prompt ${opts.prompt} never showed:\n${stdout}${stderr}`));
      }, 60_000);
      child.stdout!.on('data', (d) => { stdout += d; });
      child.stderr!.on('data', (d) => {
        stderr += d;
        if (!sent && opts.prompt.test(stderr)) {
          sent = true;
          opts.before?.();
          process.kill(-child.pid!, 'SIGINT');
          // A SIGINT that lands just before `read` blocks leaves bash's trap
          // pending until input comes; end of input wakes it, and bash runs
          // the trap before the next command.
          child.stdin!.end();
        }
      });
      child.on('close', (code, signal) => {
        clearTimeout(timer);
        child.stdin!.destroy();
        const status = code ?? (signal ? 128 + (signal === 'SIGINT' ? 2 : 9) : -1);
        resolve({ stdout, stderr, status, out: stdout + stderr });
      });
    });
  }

  /** A new folder under the sandbox. */
  dir(name: string): string {
    const d = path.join(this.tmp, name);
    mkdirSync(d, { recursive: true });
    return d;
  }

  /** A new git repo with one commit on `branch`. */
  gitRepo(name: string, branch = 'main'): string {
    const d = this.dir(name);
    this.git(d, 'init', '-q', '-b', branch);
    this.git(d, 'commit', '-q', '--allow-empty', '-m', 'init');
    return d;
  }

  /**
   * A bare repo `<name>.git` under `bare/`, with one commit on main, for
   * `--clone-url`. Returns its `file://` URL.
   */
  bareRepo(name: string): string {
    const seed = this.gitRepo(path.join('seeds', name));
    writeFileSync(path.join(seed, 'README.md'), `# ${name}\n\nThe ${name} service.\n`);
    this.git(seed, 'add', 'README.md');
    this.git(seed, 'commit', '-q', '-m', 'readme');
    const bare = path.join(this.dir('bare'), `${name}.git`);
    this.git(this.tmp, 'clone', '-q', '--bare', seed, bare);
    return `file://${bare}`;
  }

  /**
   * A git repo at `dir` (made if missing) with one commit; with `origin`, that
   * URL as its origin remote.
   */
  repoAt(dir: string, origin?: string): string {
    mkdirSync(dir, { recursive: true });
    this.git(dir, 'init', '-q', '-b', 'main');
    this.git(dir, 'commit', '-q', '--allow-empty', '-m', 'init');
    if (origin) this.git(dir, 'remote', 'add', 'origin', origin);
    return dir;
  }

  /** Run git in `cwd` with the sandbox environment; throws when it fails. */
  git(cwd: string, ...args: string[]): string {
    const r = spawnSync('git', args, { cwd, encoding: 'utf-8', env: this.env() });
    if (r.status !== 0) throw new Error(`git ${args.join(' ')}: ${r.stderr}`);
    return r.stdout;
  }

  /** Remove the sandbox. */
  cleanup(): void {
    rmSync(this.tmp, { recursive: true, force: true });
  }
}

/** Every file under `dir` (symlinks not followed), as absolute paths. */
export function walk(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const p = path.join(dir, name);
    const st = lstatSync(p);
    if (st.isDirectory()) out.push(...walk(p));
    else if (st.isFile()) out.push(p);
  }
  return out;
}

/** The files under `dir` whose bytes contain `needle`. */
export function filesContaining(dir: string, needle: string): string[] {
  return walk(dir).filter((f) => readFileSync(f).includes(needle));
}

/** The parsed JSON file at `p`. */
export function readJson(p: string): any {
  return JSON.parse(readFileSync(p, 'utf-8'));
}

/** The setup record of `root` (`.sarban/setup.json`). */
export function record(root: string): any {
  return readJson(path.join(root, '.sarban', 'setup.json'));
}

/** The generators' temp files that must never be left in a root. */
export const GENERATOR_TEMPS = ['.CLAUDE.md.tmp', '.repo-details-tmp.md', '.repo-oneliners-tmp.txt'];

/**
 * A code root in the sandbox that is the real one, except that
 * scripts/setup/ is a real folder of links to the real files minus `omit`,
 * so a test can take setup-polyrepo.sh away or put a stand-in there.
 */
export function linkedCodeRoot(sb: Sandbox, omit: string[]): string {
  const code = sb.dir('code');
  for (const name of readdirSync(REPO_ROOT)) {
    if (name === 'scripts' || name === 'node_modules' || name === '.git') continue;
    symlinkSync(path.join(REPO_ROOT, name), path.join(code, name));
  }
  const scripts = path.join(code, 'scripts');
  mkdirSync(scripts);
  for (const name of readdirSync(path.join(REPO_ROOT, 'scripts'))) {
    if (name === 'setup') continue;
    symlinkSync(path.join(REPO_ROOT, 'scripts', name), path.join(scripts, name));
  }
  const setup = path.join(scripts, 'setup');
  mkdirSync(setup);
  for (const name of readdirSync(SETUP_DIR)) {
    if (omit.includes(name)) continue;
    symlinkSync(path.join(SETUP_DIR, name), path.join(setup, name));
  }
  return code;
}
