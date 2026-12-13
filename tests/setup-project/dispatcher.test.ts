/**
 * scripts/setup/setup-project.sh, the one entry point: the type question, a
 * rerun keeps the type, the codebase warning, refused roots, a Sarban
 * checkout, and the hand-over to the type's script.
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { spawnSync } from 'node:child_process';
import { writeFileSync, existsSync, mkdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { Sandbox, DISPATCHER, REPO_ROOT, linkedCodeRoot, record } from './harness';

let sb: Sandbox;

beforeEach(() => {
  sb = new Sandbox('setup-dispatch-');
});

afterEach(() => sb.cleanup());

/** A code root whose setup-polyrepo.sh is a stand-in that prints its args. */
function codeWithFakePolyrepo(): string {
  const code = linkedCodeRoot(sb, ['setup-polyrepo.sh']);
  writeFileSync(
    path.join(code, 'scripts', 'setup', 'setup-polyrepo.sh'),
    '#!/usr/bin/env bash\necho "POLYREPO-SCRIPT $*"\n',
  );
  return code;
}

const dispatcherIn = (code: string) => path.join(code, 'scripts', 'setup', 'setup-project.sh');

/** Write a record for `root` through the helper, as a finished setup would. */
function writeRecord(root: string, type: string): void {
  const r = spawnSync(
    'python3',
    [path.join(REPO_ROOT, 'scripts', 'sb-agents-helper.py'), 'setup', 'record',
      '--root', root, '--type', type],
    { encoding: 'utf-8', env: sb.env() },
  );
  expect(r.status, r.stderr).toBe(0);
}

describe('setup-project.sh', () => {
  it('prints its usage with -h, and exits 2 on an unknown option', () => {
    const cwd = sb.dir('plain');
    const help = sb.run(DISPATCHER, ['-h'], { cwd });
    expect(help.status).toBe(0);
    expect(help.stdout).toContain('Usage: sarban setup [options]');
    const bad = sb.run(DISPATCHER, ['--bogus'], { cwd });
    expect(bad.status).toBe(2);
    expect(bad.stderr).toContain('unknown option: --bogus');
  });

  it('asks the type with single as the default', () => {
    const repo = sb.gitRepo('repo');
    const r = sb.run(DISPATCHER, ['--no-ai'], { cwd: repo, input: '\n' });
    expect(r.status, r.out).toBe(0);
    expect(r.stderr).toContain('1) Single repo  2) Polyrepo workspace [1]');
    expect(record(repo).type).toBe('single');
  });

  it('takes single under --defaults without asking', () => {
    const repo = sb.gitRepo('repo');
    const r = sb.run(DISPATCHER, ['--defaults', '--no-ai'], { cwd: repo, input: '2\n' });
    expect(r.status, r.out).toBe(0);
    expect(record(repo).type).toBe('single');
  });

  it('asks again after an answer that is not 1 or 2', () => {
    const repo = sb.gitRepo('repo');
    const r = sb.run(DISPATCHER, ['--no-ai'], { cwd: repo, input: 'x\n1\n' });
    expect(r.status, r.out).toBe(0);
    expect(r.stderr).toContain('Please answer 1 or 2.');
  });

  it('hands 2 over to setup-polyrepo.sh with the root', () => {
    const code = codeWithFakePolyrepo();
    const empty = sb.dir('empty');
    const r = sb.run(dispatcherIn(code), ['--no-ai'], { cwd: empty, input: '2\n' });
    expect(r.status, r.out).toBe(0);
    expect(r.stdout).toContain(`POLYREPO-SCRIPT --no-ai --type polyrepo --root ${empty}`);
  });

  it('says so and exits 1 while setup-polyrepo.sh does not exist', () => {
    const code = linkedCodeRoot(sb, ['setup-polyrepo.sh']);
    const empty = sb.dir('empty');
    const r = sb.run(dispatcherIn(code), ['--type', 'polyrepo'], { cwd: empty });
    expect(r.status).toBe(1);
    expect(r.stderr).toContain('The polyrepo setup is not available yet');
    expect(r.stderr).toContain('setup-polyrepo.sh does not exist');
    expect(existsSync(path.join(empty, '.sarban'))).toBe(false);
  });

  it('a single setup uses the top of the git repo from a subfolder', () => {
    const repo = sb.gitRepo('repo');
    const sub = path.join(repo, 'src', 'deep');
    mkdirSync(sub, { recursive: true });
    const r = sb.run(DISPATCHER, ['--type', 'single', '--defaults', '--no-ai'], { cwd: sub });
    expect(r.status, r.out).toBe(0);
    expect(record(repo).root).toBe(repo);
    expect(existsSync(path.join(sub, '.sarban'))).toBe(false);
  });

  describe('a folder set up before', () => {
    it('keeps the recorded type, and a different --type fails', () => {
      const repo = sb.gitRepo('repo');
      expect(sb.run(DISPATCHER, ['--type', 'single', '--defaults', '--no-ai'], { cwd: repo })
        .status).toBe(0);
      const r = sb.run(DISPATCHER, ['--type', 'polyrepo', '--rerun'], { cwd: repo });
      expect(r.status).toBe(1);
      expect(r.stderr).toContain('this folder was set up as single; a rerun keeps the type');
      expect(record(repo).runs).toBe(1);
    });

    it('describes the rerun and changes nothing when the answer is no', () => {
      const repo = sb.gitRepo('repo');
      sb.run(DISPATCHER, ['--type', 'single', '--defaults', '--no-ai'], { cwd: repo });
      const r = sb.run(DISPATCHER, [], { cwd: repo, input: 'n\n' });
      expect(r.status).toBe(0);
      expect(r.stdout).toContain('Rerun the single-repo setup?');
      // A long temp path is cut in the middle, so match the line's ends only.
      expect(r.stdout).toMatch(/^ {2}Folder: \/.*\/repo$/m);
      expect(r.stdout).toContain('A rerun goes through the same steps again.');
      expect(r.stderr).toContain('Run setup again? [y/N]');
      expect(r.stdout).toContain('Nothing changed.');
      expect(record(repo).runs).toBe(1);
    });

    it('runs again on yes, and under --defaults without asking', () => {
      const repo = sb.gitRepo('repo');
      sb.run(DISPATCHER, ['--type', 'single', '--defaults', '--no-ai'], { cwd: repo });
      const yes = sb.run(DISPATCHER, ['--no-ai'], { cwd: repo, input: 'y\n' });
      expect(yes.status, yes.out).toBe(0);
      expect(record(repo).runs).toBe(2);
      const dflt = sb.run(DISPATCHER, ['--defaults', '--no-ai'], { cwd: repo, input: 'n\n' });
      expect(dflt.status, dflt.out).toBe(0);
      expect(record(repo).runs).toBe(3);
    });

    it('hands a polyrepo record to setup-polyrepo.sh without asking the type', () => {
      const code = codeWithFakePolyrepo();
      const ws = sb.dir('ws');
      writeRecord(ws, 'polyrepo');
      const sub = path.join(ws, 'notes');
      mkdirSync(sub);
      const r = sb.run(dispatcherIn(code), ['--rerun'], { cwd: sub });
      expect(r.status, r.out).toBe(0);
      expect(r.stderr).not.toContain('1) Single repo');
      expect(r.stdout).toContain(`POLYREPO-SCRIPT --rerun --type polyrepo --root ${ws}`);
    });
  });

  describe('the codebase warning', () => {
    const codebase = () => {
      const d = sb.dir('app');
      writeFileSync(path.join(d, 'package.json'), '{}\n');
      return d;
    };

    it('lists the signs and stops on no', () => {
      const code = codeWithFakePolyrepo();
      const d = codebase();
      const r = sb.run(dispatcherIn(code), ['--type', 'polyrepo'], { cwd: d, input: 'n\n' });
      expect(r.status).toBe(1);
      expect(r.stdout).toContain('This folder looks like one codebase:');
      expect(r.stdout).toContain('it has package.json');
      expect(r.stderr).toContain('Make it a polyrepo workspace anyway? [y/N]');
      expect(r.stdout).toContain('Nothing changed.');
      expect(r.stdout).not.toContain('POLYREPO-SCRIPT');
      expect(existsSync(path.join(d, '.sarban'))).toBe(false);
    });

    it('takes no under --defaults', () => {
      const code = codeWithFakePolyrepo();
      const r = sb.run(dispatcherIn(code), ['--type', 'polyrepo', '--defaults'], {
        cwd: codebase(),
        input: 'y\n',
      });
      expect(r.status).toBe(1);
      expect(r.stdout).toContain('Nothing changed.');
    });

    it('goes on after yes, or with --confirmed-codebase without asking', () => {
      const code = codeWithFakePolyrepo();
      const d = codebase();
      const yes = sb.run(dispatcherIn(code), ['--type', 'polyrepo'], { cwd: d, input: 'y\n' });
      expect(yes.status, yes.out).toBe(0);
      expect(yes.stdout).toContain('POLYREPO-SCRIPT');
      const confirmed = sb.run(
        dispatcherIn(code), ['--type', 'polyrepo', '--confirmed-codebase'], { cwd: d },
      );
      expect(confirmed.status, confirmed.out).toBe(0);
      expect(confirmed.stdout).not.toContain('looks like one codebase');
      expect(confirmed.stdout).toContain('POLYREPO-SCRIPT');
    });

    it('is not shown for a single setup', () => {
      const d = codebase();
      const r = sb.run(DISPATCHER, ['--type', 'single', '--defaults', '--no-ai'], { cwd: d });
      expect(r.status, r.out).toBe(0);
      expect(r.stdout).not.toContain('looks like one codebase');
    });
  });

  describe('refused roots', () => {
    it('refuses $HOME as a polyrepo root', () => {
      const code = codeWithFakePolyrepo();
      const r = sb.run(dispatcherIn(code), ['--type', 'polyrepo'], { cwd: sb.home });
      expect(r.status).toBe(1);
      expect(r.stderr).toContain(`${sb.home} cannot be set up: it is your home folder`);
      expect(r.stdout).not.toContain('POLYREPO-SCRIPT');
      expect(existsSync(path.join(sb.home, '.sarban'))).toBe(false);
    });

    it('refuses $HOME as a single root, also through --root', () => {
      const r = sb.run(DISPATCHER, ['--type', 'single'], { cwd: sb.home });
      expect(r.status).toBe(1);
      expect(r.stderr).toContain('it is your home folder');
      const other = sb.dir('elsewhere');
      const r2 = sb.run(DISPATCHER, ['--type', 'single', '--root', sb.home], { cwd: other });
      expect(r2.status).toBe(1);
      expect(r2.stderr).toContain('it is your home folder');
      expect(existsSync(path.join(sb.home, '.sarban'))).toBe(false);
    });

    it('refuses / through --root', () => {
      const r = sb.run(DISPATCHER, ['--type', 'single', '--root', '/'], { cwd: sb.dir('x') });
      expect(r.status).toBe(1);
      expect(r.stderr).toContain('it is the top folder of the disk (/)');
    });

    it('fails on a --root that does not exist', () => {
      const r = sb.run(DISPATCHER, ['--root', path.join(sb.tmp, 'nope')], { cwd: sb.tmp });
      expect(r.status).toBe(1);
      expect(r.stderr).toContain('No such folder');
    });
  });

  it("runs a Sarban checkout's own setup.sh, passing --defaults on", () => {
    const checkout = sb.dir('checkout');
    mkdirSync(path.join(checkout, 'scripts', 'setup'), { recursive: true });
    writeFileSync(path.join(checkout, 'sb'), '#!/bin/sh\n', { mode: 0o755 });
    writeFileSync(path.join(checkout, 'scripts', 'sb-agents'), '#!/bin/sh\n', { mode: 0o755 });
    writeFileSync(
      path.join(checkout, 'scripts', 'setup', 'setup.sh'),
      '#!/usr/bin/env bash\necho "CHECKOUT-SETUP [$*]"\n',
    );
    const sub = path.join(checkout, 'repos', 'one');
    mkdirSync(sub, { recursive: true });
    const r = sb.run(DISPATCHER, ['--defaults', '--type', 'polyrepo'], { cwd: sub });
    expect(r.status, r.out).toBe(0);
    expect(r.stdout).toContain('CHECKOUT-SETUP [--defaults]');
    const plain = sb.run(DISPATCHER, [], { cwd: checkout });
    expect(plain.stdout).toContain('CHECKOUT-SETUP []');
    expect(existsSync(path.join(checkout, '.sarban'))).toBe(false);
  });

  it('leaves the code root alone: the record names it, nothing is written there', () => {
    const repo = sb.gitRepo('repo');
    const r = sb.run(DISPATCHER, ['--type', 'single', '--defaults', '--no-ai'], { cwd: repo });
    expect(r.status, r.out).toBe(0);
    expect(record(repo).sarban.code_root).toBe(REPO_ROOT);
    expect(existsSync(path.join(REPO_ROOT, '.sarban', 'setup.json'))).toBe(false);
    expect(readFileSync(path.join(repo, '.sarban', '.gitignore'), 'utf-8')).toBe('*\n');
  });
});
