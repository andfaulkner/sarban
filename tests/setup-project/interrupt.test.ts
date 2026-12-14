/**
 * An interrupted setup run leaves nothing behind (plan: Part C of
 * docs/todos/todo-sarban-setup-followups.md). Each run is stopped with SIGINT
 * at its first settings question, as Ctrl-C would: a first run takes back the
 * empty folders and the comment-only settings file it made, and keeps
 * anything that existed before or that the user put there; a rerun removes
 * nothing.
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { writeFileSync, readFileSync, existsSync, mkdirSync, readdirSync } from 'node:fs';
import path from 'node:path';
import { Sandbox, POLYREPO, SINGLE, walk } from './harness';

let sb: Sandbox;

beforeEach(() => {
  sb = new Sandbox('setup-int-');
  sb.stub('gum', 'exit 1');
});

afterEach(() => sb.cleanup());

/** The first question a run asks about settings, first run or rerun. */
const FIRST_PROMPT = /use it in this folder\? \[Y|Go through the settings again\?/;

/** Each file under `dir` with its bytes, for a before / after compare. */
const snapshot = (dir: string) =>
  Object.fromEntries(walk(dir).sort().map((f) => [f, readFileSync(f, 'utf-8')]));

describe('an interrupted first polyrepo run', () => {
  it('leaves an empty folder empty', async () => {
    const ws = sb.dir('ws');
    const r = await sb.interrupt(POLYREPO, ['--no-ai'], { cwd: ws, prompt: FIRST_PROMPT });
    expect(r.status, r.out).toBe(130);
    expect(readdirSync(ws)).toEqual([]);
  });

  it('keeps a .claude/ that was there before, and the file in it', async () => {
    const ws = sb.dir('ws');
    mkdirSync(path.join(ws, '.claude'));
    writeFileSync(path.join(ws, '.claude', 'settings.json'), '{"mine": true}\n');
    const r = await sb.interrupt(POLYREPO, ['--no-ai'], { cwd: ws, prompt: FIRST_PROMPT });
    expect(r.status, r.out).toBe(130);
    expect(readdirSync(ws)).toEqual(['.claude']);
    expect(readFileSync(path.join(ws, '.claude', 'settings.json'), 'utf-8')).toBe(
      '{"mine": true}\n',
    );
  });

  it('keeps repos/ when the user put a file in it during the run', async () => {
    const ws = sb.dir('ws');
    const mine = path.join(ws, 'repos', 'notes.md');
    const r = await sb.interrupt(POLYREPO, ['--no-ai'], {
      cwd: ws,
      prompt: FIRST_PROMPT,
      before: () => writeFileSync(mine, 'mine\n'),
    });
    expect(r.status, r.out).toBe(130);
    expect(readdirSync(ws)).toEqual(['repos']);
    expect(readFileSync(mine, 'utf-8')).toBe('mine\n');
  });

  it('keeps .sarban/.env when it holds a setting', async () => {
    const ws = sb.dir('ws');
    const env = path.join(ws, '.sarban', '.env');
    const r = await sb.interrupt(POLYREPO, ['--no-ai'], {
      cwd: ws,
      prompt: FIRST_PROMPT,
      before: () => writeFileSync(env, readFileSync(env, 'utf-8') + 'JIRA_DOMAIN=\n'),
    });
    expect(r.status, r.out).toBe(130);
    expect(readFileSync(env, 'utf-8')).toContain('JIRA_DOMAIN=');
    expect(existsSync(path.join(ws, '.claude'))).toBe(false);
    expect(existsSync(path.join(ws, 'repos'))).toBe(false);
  });
});

describe('an interrupted first single-repo run', () => {
  it('leaves no .sarban/', async () => {
    const repo = sb.gitRepo('app');
    const before = snapshot(repo);
    const r = await sb.interrupt(SINGLE, ['--no-ai'], { cwd: repo, prompt: FIRST_PROMPT });
    expect(r.status, r.out).toBe(130);
    expect(existsSync(path.join(repo, '.sarban'))).toBe(false);
    expect(readdirSync(repo)).toEqual(['.git']);
    expect(snapshot(repo)).toEqual(before);
  });
});

describe('an interrupted rerun', () => {
  it('changes nothing', async () => {
    const ws = sb.dir('ws');
    const first = sb.run(POLYREPO, ['--defaults', '--no-ai'], { cwd: ws });
    expect(first.status, first.out).toBe(0);
    const before = snapshot(ws);
    const r = await sb.interrupt(POLYREPO, ['--no-ai'], { cwd: ws, prompt: FIRST_PROMPT });
    expect(r.status, r.out).toBe(130);
    expect(snapshot(ws)).toEqual(before);
    expect(existsSync(path.join(ws, '.sarban', 'setup.json'))).toBe(true);
    expect(existsSync(path.join(ws, 'repos'))).toBe(true);
  });
});
