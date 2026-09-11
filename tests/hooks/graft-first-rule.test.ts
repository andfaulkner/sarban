import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import path from 'node:path';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const RULE_PATH = path.join(REPO_ROOT, '.claude', 'rules', 'graft-first.md');

describe('.claude/rules/graft-first.md', () => {
  it('exists and stays under 40 lines', () => {
    const content = readFileSync(RULE_PATH, 'utf8');
    const lines = content.split('\n');
    const lineCount = lines[lines.length - 1] === '' ? lines.length - 1 : lines.length;
    expect(lineCount).toBeLessThan(40);
  });
});
