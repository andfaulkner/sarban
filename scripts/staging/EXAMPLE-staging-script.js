// EXAMPLE staging automation script.
// Put scripts here that drive a staging environment (log in, open a page,
// create test data). Copy this file, rename it, and fill in main().
// For browser control, see the pinchtab skill: .claude/skills/pinchtab/SKILL.md
// Shared helpers belong in ./shared/.

async function main() {
  const [target] = process.argv.slice(2);
  if (!target) {
    console.error('usage: node EXAMPLE-staging-script.js <target>');
    process.exit(1);
  }
  // 1. Check you are logged in to the staging environment.
  // 2. Do the work (call an API, or drive the browser with pinchtab).
  // 3. Print the result so a calling agent can read it.
  console.log(`would run against ${target}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
