import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import { spawnSync } from 'node:child_process';
import {
  mkdtempSync,
  rmSync,
  mkdirSync,
  writeFileSync,
  readFileSync,
  copyFileSync,
  existsSync,
  readdirSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const GENERATOR_SRC = path.join(REPO_ROOT, 'scripts', 'graft', 'generate-bridge-nodes.mjs');

/**
 * Builds a throwaway workspace with two fake repos:
 * - `provider` exposes `./Hooks` via a webpack.config.ts and publishes
 *   `@cloudbeds/provider` in its package.json.
 * - `consumer` declares a `provider` remote alias in its own webpack.config.ts
 *   and imports `provider/Hooks` (federation alias) and `@cloudbeds/provider`
 *   (plain npm import) from its src/.
 *
 * Federation mode (decision 17): each repo's bridge nodes live in its own
 * `graft/children/<name>/`, gated on `graft/children/_workspace/workspace.json`
 * existing. Neither fake repo is named `mfd-root` or `mfd-remotes`, so the
 * roster/integration-map nodes land in the alphabetically first repo:
 * `consumer` (before `provider`).
 *
 * Line numbers below are load-bearing — the test asserts `covers` against
 * them exactly, so keep the config files' shape in sync with the assertions.
 */
function createFixture(): string {
  const dir = mkdtempSync(path.join(tmpdir(), 'graft-bridge-nodes-'));

  mkdirSync(path.join(dir, '.claude', 'integration-map'), { recursive: true });
  mkdirSync(path.join(dir, 'scripts', 'graft'), { recursive: true });
  mkdirSync(path.join(dir, 'graft', 'children', '_workspace'), { recursive: true });
  mkdirSync(path.join(dir, 'graft', 'children', 'provider'), { recursive: true });
  mkdirSync(path.join(dir, 'graft', 'children', 'consumer'), { recursive: true });
  mkdirSync(path.join(dir, 'repos', 'provider', 'src', 'hooks'), { recursive: true });
  mkdirSync(path.join(dir, 'repos', 'consumer', 'src'), { recursive: true });

  writeFileSync(
    path.join(dir, 'graft', 'children', '_workspace', 'workspace.json'),
    JSON.stringify({ version: 1, children: ['consumer', 'provider'] }, null, 2),
  );

  copyFileSync(GENERATOR_SRC, path.join(dir, 'scripts', 'graft', 'generate-bridge-nodes.mjs'));

  writeFileSync(path.join(dir, '.claude', 'selected-repos.txt'), 'provider\nconsumer\n');
  writeFileSync(path.join(dir, '.claude', 'base-branches.txt'), 'provider\tdev\nconsumer\tdev\n');
  writeFileSync(
    path.join(dir, '.claude', 'repo-oneliners.txt'),
    'provider\tExposes Hooks to consuming MFEs\nconsumer\tConsumes provider Hooks\n',
  );
  writeFileSync(
    path.join(dir, '.claude', 'integration-map', 'integration-data.json'),
    JSON.stringify({ generatedAt: '2026-01-01T00:00:00.000Z', federation: {} }),
  );

  // Line 1: export default {
  // Line 2:   wmfPluginOptions: {
  // Line 3:     exposes: {
  // Line 4:       './Hooks': './src/hooks/index.ts',
  // Line 5:     },
  // Line 6:     remotes: {},
  // Line 7:   },
  // Line 8: };
  writeFileSync(
    path.join(dir, 'repos', 'provider', 'webpack.config.ts'),
    [
      'export default {',
      '  wmfPluginOptions: {',
      '    exposes: {',
      "      './Hooks': './src/hooks/index.ts',",
      '    },',
      '    remotes: {},',
      '  },',
      '};',
      '',
    ].join('\n'),
  );
  writeFileSync(
    path.join(dir, 'repos', 'provider', 'package.json'),
    JSON.stringify({ name: '@cloudbeds/provider', version: '1.0.0' }, null, 2),
  );
  writeFileSync(
    path.join(dir, 'repos', 'provider', 'src', 'hooks', 'index.ts'),
    'export function useHooks() { return null; }\n',
  );

  // Line 1: export default {
  // Line 2:   wmfPluginOptions: {
  // Line 3:     remotes: {
  // Line 4:       provider: 'provider@http://localhost:9999/remoteEntry.js',
  // Line 5:     },
  // Line 6:   },
  // Line 7: };
  writeFileSync(
    path.join(dir, 'repos', 'consumer', 'webpack.config.ts'),
    [
      'export default {',
      '  wmfPluginOptions: {',
      '    remotes: {',
      "      provider: 'provider@http://localhost:9999/remoteEntry.js',",
      '    },',
      '  },',
      '};',
      '',
    ].join('\n'),
  );
  writeFileSync(
    path.join(dir, 'repos', 'consumer', 'package.json'),
    JSON.stringify({ name: '@cloudbeds/consumer', version: '1.0.0' }, null, 2),
  );
  writeFileSync(
    path.join(dir, 'repos', 'consumer', 'src', 'index.ts'),
    [
      "import { useHooks } from 'provider/Hooks';",
      "import { helper } from '@cloudbeds/provider';",
      'export { useHooks, helper };',
      '',
    ].join('\n'),
  );

  // A stale bridge node from a repo that has since left the selection —
  // one under a still-selected child (provider) and one under a child dir
  // that no longer corresponds to any selected repo at all.
  writeFileSync(path.join(dir, 'graft', 'children', 'provider', 'xrepo-old.md'), '---\nslug: "xrepo-old"\n---\nstale\n');
  mkdirSync(path.join(dir, 'graft', 'children', 'gone'), { recursive: true });
  writeFileSync(path.join(dir, 'graft', 'children', 'gone', 'xrepo-old.md'), '---\nslug: "xrepo-old"\n---\nstale\n');

  return dir;
}

function runGenerator(dir: string): { code: number; stdout: string; stderr: string } {
  const result = spawnSync('node', [path.join(dir, 'scripts', 'graft', 'generate-bridge-nodes.mjs')], {
    cwd: dir,
    encoding: 'utf-8',
  });
  return { code: result.status ?? -1, stdout: result.stdout, stderr: result.stderr };
}

/** Reads a bridge node from its owning child's dir, e.g. readNode(dir, 'provider', 'xrepo-federation-provider.md'). */
function readNode(dir: string, child: string, filename: string): string {
  return readFileSync(path.join(dir, 'graft', 'children', child, filename), 'utf-8');
}

function stripGeneratedAt(content: string): string {
  return content.replace(/^generated_at:.*$/m, 'generated_at: "<stripped>"');
}

describe('generate-bridge-nodes.mjs', () => {
  let dir: string;

  beforeAll(() => {
    dir = createFixture();
  });

  afterAll(() => rmSync(dir, { recursive: true, force: true }));

  it('runs cleanly and reports how many nodes it wrote', () => {
    const { code, stdout } = runGenerator(dir);
    expect(code).toBe(0);
    expect(stdout).toMatch(/bridge nodes: \d+ written/);
  });

  it('writes the federation node into the owning repo (provider) child dir', () => {
    const content = readNode(dir, 'provider', 'xrepo-federation-provider.md');
    expect(content).toMatch(/slug: "xrepo-federation-provider"/);
    expect(content).toMatch(/type: "concept"/);
  });

  it('writes the package node for @cloudbeds/provider into the owning repo child dir', () => {
    const content = readNode(dir, 'provider', 'xrepo-package-cloudbeds-provider.md');
    expect(content).toMatch(/slug: "xrepo-package-cloudbeds-provider"/);
    expect(content).toMatch(/owned by `provider`/);
  });

  it('writes the roster node into the alphabetically-first child (consumer — neither fixture repo is mfd-root/mfd-remotes)', () => {
    const content = readNode(dir, 'consumer', 'xrepo-roster.md');
    expect(content).toMatch(/slug: "xrepo-roster"/);
    expect(content).toMatch(/`provider`/);
    expect(content).toMatch(/`consumer`/);
  });

  it('writes the integration-map pointer node alongside the roster node', () => {
    const content = readNode(dir, 'consumer', 'xrepo-integration-map.md');
    expect(content).toMatch(/slug: "xrepo-integration-map"/);
  });

  it('does not write a federation node for the consumer (it exposes nothing)', () => {
    expect(existsSync(path.join(dir, 'graft', 'children', 'consumer', 'xrepo-federation-consumer.md'))).toBe(false);
  });

  it('covers the exposes and remotes blocks at their exact fixture line numbers, child-relative (no repos/provider/ prefix)', () => {
    const content = readNode(dir, 'provider', 'xrepo-federation-provider.md');
    expect(content).toMatch(/^\s*- "webpack\.config\.ts:L3-L5"/m);
    expect(content).toMatch(/^\s*- "webpack\.config\.ts:L6-L6"/m);
    expect(content).not.toMatch(/repos\/provider\//);
    const exposesRow = content.split('\n').find((l) => l.includes('./Hooks') && l.includes('|'));
    expect(exposesRow).toBeDefined();
    expect(exposesRow).toContain('./src/hooks/index.ts');
    expect(exposesRow).toMatch(/\| 4 \|/);
  });

  it('counts the consumer alias import correctly', () => {
    const content = readNode(dir, 'provider', 'xrepo-federation-provider.md');
    expect(content).toMatch(/\| `consumer` \| 1 \|/);
  });

  it('counts the consumer package import correctly', () => {
    const content = readNode(dir, 'provider', 'xrepo-package-cloudbeds-provider.md');
    expect(content).toMatch(/\| `consumer` \| 1 \|/);
  });

  it('suggests --in <name>/ (no repos/ prefix) in the "Next command" section', () => {
    const content = readNode(dir, 'provider', 'xrepo-federation-provider.md');
    expect(content).toMatch(/--in consumer\//);
    expect(content).not.toMatch(/--in repos\//);
  });

  it('removes a stale xrepo-*.md node from a still-selected child (provider)', () => {
    expect(existsSync(path.join(dir, 'graft', 'children', 'provider', 'xrepo-old.md'))).toBe(false);
  });

  it('removes a stale xrepo-*.md node from a child dir no longer in the selection at all', () => {
    expect(existsSync(path.join(dir, 'graft', 'children', 'gone', 'xrepo-old.md'))).toBe(false);
  });

  it('produces byte-identical output (modulo generated_at) on a re-run', () => {
    function snapshot(): Map<string, string> {
      const out = new Map<string, string>();
      for (const child of readdirSync(path.join(dir, 'graft', 'children'))) {
        const childDir = path.join(dir, 'graft', 'children', child);
        for (const entry of readdirSync(childDir)) {
          if (entry.startsWith('xrepo-') && entry.endsWith('.md')) {
            out.set(`${child}/${entry}`, stripGeneratedAt(readNode(dir, child, entry)));
          }
        }
      }
      return out;
    }

    const before = snapshot();

    const { code } = runGenerator(dir);
    expect(code).toBe(0);

    const after = snapshot();

    expect([...after.keys()].sort()).toEqual([...before.keys()].sort());
    for (const [name, content] of before) {
      expect(after.get(name)).toBe(content);
    }
  });

  it('exits 0 with a warning and writes nothing when graft/children/_workspace/workspace.json does not exist', () => {
    const bareDir = mkdtempSync(path.join(tmpdir(), 'graft-bridge-nodes-bare-'));
    try {
      mkdirSync(path.join(bareDir, '.claude'), { recursive: true });
      mkdirSync(path.join(bareDir, 'scripts', 'graft'), { recursive: true });
      copyFileSync(GENERATOR_SRC, path.join(bareDir, 'scripts', 'graft', 'generate-bridge-nodes.mjs'));
      writeFileSync(path.join(bareDir, '.claude', 'selected-repos.txt'), '');

      const { code, stderr } = runGenerator(bareDir);
      expect(code).toBe(0);
      expect(stderr).toMatch(/does not exist yet/);
      expect(existsSync(path.join(bareDir, 'graft'))).toBe(false);
    } finally {
      rmSync(bareDir, { recursive: true, force: true });
    }
  });
});
