import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const CB_PATH = join(__dirname, '..', '..', 'cb');
const cbScript = readFileSync(CB_PATH, 'utf8');

// ─── Syntax ─────────────────────────────────────────────────────────────────

describe('sb script syntax', () => {
  it('passes bash -n', async () => {
    const { execaSync } = await import('execa');
    execaSync('bash', ['-n', CB_PATH]);
  });
});

// ─── Menu item definitions ──────────────────────────────────────────────────

function extractMenuItems(): Array<{
  name: string;
  desc: string;
  cmd: string;
  category: string;
}> {
  const items: Array<{
    name: string;
    desc: string;
    cmd: string;
    category: string;
  }> = [];

  const blockMatch = cbScript.match(
    /local -a _items=\(\s*([\s\S]*?)\n\s*\)/,
  );
  if (!blockMatch) return items;
  const block = blockMatch[1];

  const re = /"([^"|]+)\|([^"|]+)\|([^"|]+)\|([^"|]+)"/g;
  for (const m of block.matchAll(re)) {
    items.push({
      name: m[1],
      desc: m[2],
      cmd: m[3],
      category: m[4],
    });
  }
  return items;
}

describe('menu item definitions', () => {
  const items = extractMenuItems();

  it('has at least 15 menu items', () => {
    expect(items.length).toBeGreaterThanOrEqual(15);
  });

  it('every item has a non-empty name', () => {
    for (const item of items) {
      expect(item.name.trim().length).toBeGreaterThan(0);
    }
  });

  it('every item has a non-empty description', () => {
    for (const item of items) {
      expect(item.desc.trim().length).toBeGreaterThan(0);
    }
  });

  it('every item has a non-empty command', () => {
    for (const item of items) {
      expect(item.cmd.trim().length).toBeGreaterThan(0);
    }
  });

  it('every item has a valid category', () => {
    const validCategories = [
      'Workspace',
      'Git',
      'Tickets',
      'Worktrees',
      'Frontend',
      'Productivity',
      'Staging',
      'Docs',
      'Testing',
    ];
    for (const item of items) {
      expect(validCategories).toContain(item.category);
    }
  });

  it('no duplicate commands', () => {
    const cmds = items.map((i) => i.cmd);
    expect(new Set(cmds).size).toBe(cmds.length);
  });

  it('no duplicate names', () => {
    const names = items.map((i) => i.name);
    expect(new Set(names).size).toBe(names.length);
  });
});

// ─── Category assignments ───────────────────────────────────────────────────

describe('category assignments', () => {
  const items = extractMenuItems();
  const byCategory = new Map<string, string[]>();
  for (const item of items) {
    const list = byCategory.get(item.category) ?? [];
    list.push(item.name);
    byCategory.set(item.category, list);
  }

  it('Workspace category includes setup', () => {
    expect(byCategory.get('Workspace')).toContain('setup');
  });

  it('Git category includes git status', () => {
    expect(byCategory.get('Git')).toContain('git status');
  });

  it('Frontend category includes launch-frontend', () => {
    expect(byCategory.get('Frontend')).toContain('launch-frontend');
  });

  it('Productivity category includes jira-tickets', () => {
    expect(byCategory.get('Productivity')).toContain('jira-tickets');
  });

  it('Staging category includes create-reservation', () => {
    expect(byCategory.get('Staging')).toContain('create-reservation');
  });

  it('Docs category includes regenerate-api-routes', () => {
    expect(byCategory.get('Docs')).toContain('regenerate-api-routes');
  });

  it('Testing category includes test', () => {
    expect(byCategory.get('Testing')).toContain('test');
  });
});

// ─── Sort mode definitions ──────────────────────────────────────────────────

describe('sort modes', () => {
  it('script defines exactly 3 sort modes', () => {
    const match = cbScript.match(
      /sort_modes=\("([^"]+)"\s+"([^"]+)"\s+"([^"]+)"\)/,
    );
    expect(match).not.toBeNull();
    expect(match![1]).toBe('category');
    expect(match![2]).toBe('original');
    expect(match![3]).toBe('alphabetical');
  });

  it('defaults to category sort (sort_idx=0)', () => {
    expect(cbScript).toContain('local sort_idx=0');
  });
});

// ─── Category ordering ─────────────────────────────────────────────────────

describe('category display order', () => {
  it('defines category order in the expected sequence', () => {
    const match = cbScript.match(
      /cat_order=\(([^)]+)\)/,
    );
    expect(match).not.toBeNull();
    const cats = match![1]
      .replace(/"/g, '')
      .split(/\s+/)
      .filter(Boolean);
    expect(cats).toEqual([
      'Workspace',
      'Git',
      'Tickets',
      'Worktrees',
      'Frontend',
      'Productivity',
      'Staging',
      'Docs',
      'Testing',
    ]);
  });
});

// ─── Command handler coverage ───────────────────────────────────────────────

describe('command handler completeness', () => {
  const items = extractMenuItems();

  it('every menu command has a case in run_command', () => {
    for (const item of items) {
      const cmd = item.cmd;
      const hasCase =
        cbScript.includes(`${cmd})`) ||
        cbScript.includes(`${cmd}|`);
      expect(hasCase, `Missing case for command: ${cmd}`).toBe(true);
    }
  });
});

// ─── Help text coverage ────────────────────────────────────────────────────

describe('help text', () => {
  it('mentions regenerate-api-routes', () => {
    expect(cbScript).toContain('regenerate-api-routes');
  });

  it('mentions Tab key for sort mode in the menu footer', () => {
    expect(cbScript).toContain('Tab Sort:');
  });
});
