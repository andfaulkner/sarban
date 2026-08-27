# Lint and Typecheck

A PostToolUse hook auto-formats every `.ts`/`.tsx`/`.js`/`.jsx`/`.json`/`.css` file on Edit/Write. It detects the repo's formatter (biome, prettier, or eslint) and runs it in `--write`/`--fix` mode. You do not need to format files yourself.

Run `npm run lint` and `npm run lint:ts` once per repo **before committing or reporting a task as complete** - not after every edit. The hook keeps files formatted between edits; the manual check is a final gate.

When running `npm run lint`:
- Do NOT pass extra flags (`--no-error-on-unmatched-pattern`, `--fix`, etc.) - the npm script already configures the right arguments for the repo's linter (biome or eslint).
- If lint fails, fix the issues and re-run `npm run lint` (not a direct `biome` or `eslint` invocation with custom flags).
- Different repos use different linters. Use `npm run lint`, never a direct tool invocation, so the repo's own config applies.
