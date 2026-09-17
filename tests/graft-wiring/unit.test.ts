import { describe, it, expect } from 'vitest';
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';

const ROOT = path.resolve(__dirname, '..', '..');
const read = (rel: string): string => readFileSync(path.join(ROOT, rel), 'utf-8');
const exists = (rel: string): boolean => existsSync(path.join(ROOT, rel));

/**
 * graft's upkeep rewires any repo where it finds a shim at
 * .claude/helpers/graft-*.cjs or a settings entry naming one: it rewrites the
 * shims with a machine-specific BAKED path, re-merges its hook blocks into
 * settings.json, and resets the .mcp.json graft entry. This workspace keeps its
 * wiring under scripts/graft/ so graft sees nothing to rewrite. These tests turn
 * a silent re-wire (or a version drift that breaks the patch) into a red test.
 */
describe('graft wiring', () => {
  it('has no shim where graft looks for one', () => {
    expect(exists('.claude/helpers/graft-hooks.cjs')).toBe(false);
    expect(exists('.claude/helpers/graft-statusline.cjs')).toBe(false);
  });

  it('routes every graft hook and the subagent statusline through scripts/graft/claude-hook.sh', () => {
    const settings = read('.claude/settings.json');
    expect(settings).not.toContain('graft-hooks.cjs');
    expect(settings).not.toContain('graft-statusline.cjs');
    for (const event of ['session-start', 'prompt', 'stop', 'tool-savings', 'post-edit', 'statusline']) {
      expect(settings).toContain(`scripts/graft/claude-hook.sh\\" ${event}`);
    }
  });

  it('statusline.sh renders the graft line through the wrapper', () => {
    expect(read('.claude/statusline.sh')).toContain('scripts/graft/claude-hook.sh');
  });

  it('wrapper sets the full federation environment and execs the entry', () => {
    const wrapper = read('scripts/graft/claude-hook.sh');
    for (const v of ['CLAUDE_PROJECT_DIR', 'GRAFT_DIR', 'GRAFT_CONTEXT_MAP', 'GRAFT_NO_GITIGNORE', 'GRAFT_NO_IGNORE', 'GRAFT_TEST_SYNC_RUN']) {
      expect(wrapper).toContain(`export ${v}=`);
    }
    expect(wrapper).toContain('exec node "$WS/scripts/graft/graft-entry.cjs"');
  });

  it('entry shim carries no machine-specific path', () => {
    const entry = read('scripts/graft/graft-entry.cjs');
    expect(entry).not.toMatch(/BAKED/);
    expect(entry).not.toMatch(/\/Users\//);
  });

  it('pins graft to the exact version the patch was made for', () => {
    const pkg = JSON.parse(read('package.json'));
    const version: string = pkg.devDependencies['@nanonets/graft'];
    expect(version).toMatch(/^\d+\.\d+\.\d+$/);
    expect(exists(`patches/@nanonets+graft+${version}.patch`)).toBe(true);
    const lock = JSON.parse(read('package-lock.json'));
    expect(lock.packages[''].devDependencies['@nanonets/graft']).toBe(version);
    expect(lock.packages['node_modules/@nanonets/graft'].version).toBe(version);
  });

  it('patch is applied to the installed package', () => {
    const nodeFile = 'node_modules/@nanonets/graft/dist/context/node-file.js';
    const workspace = 'node_modules/@nanonets/graft/dist/graph/workspace.js';
    if (!exists(nodeFile)) return; // no install here (CI without node_modules)
    expect(read(nodeFile)).toContain('GRAFT_CONTEXT_MAP');
    expect(read(workspace)).toContain('savedForHits');
  });

  it('.mcp.json.example runs the workspace-mode MCP server with the federation env', () => {
    const graft = JSON.parse(read('.mcp.json.example')).mcpServers.graft;
    expect(graft.command).toBe('npx');
    expect(graft.args).toEqual(['graft', 'mcp', 'repos']);
    expect(graft.env.GRAFT_CONTEXT_MAP).toBe('__WORKSPACE__/repos=__WORKSPACE__/graft/children');
    expect(graft.env.GRAFT_NO_REFRESH).toBe('1');
  });
});
