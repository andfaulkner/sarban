// EXAMPLE browser test action.
// An action is one small, reusable step of a browser test (open a page,
// click a button, fill a form). Copy this file, rename it, and fill in run().
// For browser control, see the pinchtab skill: .claude/skills/pinchtab/SKILL.md

export async function run({ url }) {
  if (!url) throw new Error('url is required');
  // 1. Navigate:  pinchtab nav <url>
  // 2. Act:       pinchtab click "label" / pinchtab fill <ref> "value"
  // 3. Verify:    pinchtab snap --interactive, or pinchtab text
  return { ok: true, url };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  run({ url: process.argv[2] }).then((r) => console.log(JSON.stringify(r)));
}
