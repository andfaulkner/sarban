import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

/**
 * Drift guard: `fix-environment.sh` automates a subset of the "Known Issues"
 * in `.claude/skills/debug-environment/SKILL.md`. If the skill's issue titles
 * for the deterministic cases change, the script's section headers must too,
 * otherwise the script silently falls out of sync with the canonical doc.
 *
 * This test asserts the script's `▸ <section>` headers line up with the first
 * three numbered issues in the skill. It's intentionally loose: it only cares
 * that a keyword from each skill issue appears in the corresponding script
 * section header, not that they match verbatim.
 */

const REPO_ROOT = join(__dirname, '..', '..');
const SKILL_PATH = join(
  REPO_ROOT,
  '.claude/skills/debug-environment/SKILL.md',
);
const SCRIPT_PATH = join(REPO_ROOT, 'scripts/fix-environment.sh');

function extractIssues(skill: string): Map<number, string> {
  const issues = new Map<number, string>();
  const re = /^### (\d+)\. (.+)$/gm;
  for (const m of skill.matchAll(re)) {
    issues.set(Number(m[1]), m[2].trim());
  }
  return issues;
}

function extractScriptSections(script: string): string[] {
  // Grab everything between `▸ ` and `${RESET}`; tolerant of interpolated vars.
  return [...script.matchAll(/▸ (.+?)\$\{RESET\}/g)].map((m) => m[1].trim());
}

describe('fix-environment ↔ debug-environment skill drift', () => {
  const skill = readFileSync(SKILL_PATH, 'utf8');
  const script = readFileSync(SCRIPT_PATH, 'utf8');
  const issues = extractIssues(skill);
  const sections = extractScriptSections(script);

  it('skill has at least 3 numbered issues', () => {
    expect(issues.size).toBeGreaterThanOrEqual(3);
    expect(issues.get(1)).toBeDefined();
    expect(issues.get(2)).toBeDefined();
    expect(issues.get(3)).toBeDefined();
  });

  it('script covers skill Issue 1 (frontend env not started)', () => {
    const title = issues.get(1)!.toLowerCase();
    expect(title).toMatch(/env.*not started|not started|env/);
    expect(
      sections.some((s) => /frontend|environment/i.test(s)),
    ).toBe(true);
  });

  it('script covers skill Issue 2 (specific container stopped)', () => {
    const title = issues.get(2)!.toLowerCase();
    expect(title).toMatch(/container.*(missing|stopped)|container/);
    expect(sections.some((s) => /container/i.test(s))).toBe(true);
  });

  it('script covers skill Issue 3 (Traefik not routing)', () => {
    const title = issues.get(3)!.toLowerCase();
    expect(title).toMatch(/traefik/);
    expect(sections.some((s) => /traefik/i.test(s))).toBe(true);
  });

  it('script references the skill by name for Phase 2 hand-off', () => {
    expect(script).toMatch(/\/debug-environment/);
  });

  it('script stays narrow — does not automate skill issues 4+ (cookies, DNS, HTTP-vs-HTTPS, proxy)', () => {
    // Guardrail: we intentionally leave these to Claude. Catching the script
    // quietly growing a cookie/DNS/proxy check prompts a design decision —
    // update this list or move the logic to the skill first.
    // (rspack cache clearing was promoted to the script in b7d8e85, so it is
    // no longer on this list.)
    const forbidden = [
      /front_url\s*=/i,
      /document\.cookie/i,
      /dig\s+@/,
      /nslookup/i,
    ];
    for (const pattern of forbidden) {
      expect(script).not.toMatch(pattern);
    }
  });
});
