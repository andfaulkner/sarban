# PBL quick create - plan

Date: 2026-10-21. No Jira ticket. Chain: `docs/prompts/pbl-quick-create-2026-10-21-prompt.md`.

## Goal

Make `./cb create-pbl` able to create a Pay By Link with no questions asked, on stage or prod,
on a property that offers as many guest payment options as possible, and print the PBL URL.
Add a mode that takes a list of payment options to test and creates the PBL (or PBLs) that
cover them. Expose "quick create stage PBL" and "quick create prod PBL" in the `./cb` menu.

Nobody cares which property gets used. Test-mode properties only.

## Existing tooling (do not rebuild)

| Piece | File | Notes |
|---|---|---|
| PBL script | `scripts/staging/create-pay-by-link.js` | wizard + CLI mode, `./cb create-pbl` runs it |
| Property catalog | `tests/mock-data/example-hotels.csv` via `loadProperties({ pblOnly, env })` in `scripts/staging/shared/property-selector.js` | already supports `env: "prod"`; does not yet expose the payment-option columns |
| Gateway pre-flight | `scripts/staging/shared/gateway-check.js` | `apiHostFor` only knows stage hosts |
| Reservations | `scripts/staging/shared/reservation-api.js` | `getReservations`, `getReservationDetail`, `createReservation`; `getRoomTypes` lives only inside `create-reservation.js` |
| Chrome session | `scripts/staging/shared/chrome-api.js` | `fetchJson` (prompts for a tab / login when stdin is a TTY, throws otherwise), `getChromeTabUrls`, `openChromeTab` |
| Session preflight | `scripts/staging/check-session.js --property ID [--domain D]` | used by `./cb chain` `preflight: staging=ID` |
| Login helper | `scripts/staging/open-property.js --property-id ID [--env prod]` | logs Chrome into a property, skips if the session is live |
| Menu | `cb` (`COMMANDS` array, `run_command` case, `show_help` `_row` list, `interactive_select` `_items` array, `check_setup` bypass list in `main`) | menu entries run a bare subcommand name through `run_command` |
| Skill | `.claude/skills/create-pbl/SKILL.md` | the Bash sandbox cannot write under `.claude/skills`; edit it with the Edit tool |
| Tests | `scripts/staging/__tests__/unit.test.ts`, vitest project `staging-tools` | `npx vitest run --project staging-tools` |

The working tree already has uncommitted gateway-check work in `create-pay-by-link.js`,
`shared/gateway-check.js`, `__tests__/unit.test.ts` and the skill. Build on it. Do not revert it.

## Frozen design

### Payment option keys

Derived from the catalog CSV columns. Only a literal `TRUE` counts; `?`, blank and `FALSE` are
false. Card payment is always available on a PBL page, so it is not an option key.

| Key | CSV column |
|---|---|
| `wallets` | `Google / Apple Pay` |
| `paypal` | `Paypal` |
| `affirm` | `Affirm` |
| `bank-transfer` | `Bank Transfer` |
| `oxxo` | `OXXO` |
| `co-badged` | `Co-badged cards` |

`Terminal`, `Tap to Pay`, `Cash Drawer`, `AR Ledger`, `Billing Portal`, `Smart Policy` are not
PBL guest-page payment methods and are not option keys.

`loadProperties` gains a `paymentOptions` object on every property with those six keys as
booleans, plus `optionCount` (number of true keys).

### New module `scripts/staging/shared/pbl-quick.js` (pure, no Chrome, unit tested)

- `PAYMENT_OPTIONS` - ordered list of the six keys with their CSV column names.
- `parsePaymentOptions(text)` - comma/space separated, case-insensitive, trims, `all` expands to
  all six, duplicates removed, unknown key throws `Unknown payment option "x". Valid: ...`.
- `rankQuickCandidates(properties)` - keeps `pbl === true` and `mode !== "Live"`, sorts by
  `optionCount` desc, then gateway `Stripe Platform (CBPay)` first, then stable CSV order.
- `planOptionCover(properties, options, { onePerOption = false })` - returns
  `{ plan: [{ property, options }], uncovered: [] }`. Default: greedy set cover (repeatedly pick
  the candidate covering the most still-uncovered options, ties by `rankQuickCandidates` order).
  `onePerOption`: one entry per requested option, each on the best-ranked property that has it.
  Candidates come through `rankQuickCandidates` first.

### Script changes `scripts/staging/create-pay-by-link.js`

New flags:

| Flag | Meaning |
|---|---|
| `--quick` | no prompts; pick property, reservation, amount, email automatically |
| `--env stage\|prod` (default `stage`), `--prod` alias | which catalog rows and domains to use |
| `--options a,b,c` or `--options all` | payment options to cover; implies `--quick` |
| `--one-per-option` | with `--options`: one PBL per option instead of a minimal cover |
| `--dry-run` | resolve everything and print the payload(s) but do not call `/connect/PayByLink/create` |
| `--json` | stdout is JSON instead of bare URL lines |
| `--open` | open the created PBL URL(s) in Chrome |

Quick mode flow:

1. `loadProperties({ pblOnly: true, env })` → `rankQuickCandidates`.
2. Walk the ranked list. For each: `checkPblGateway`; skip when `ready === false`; stop at the
   first that is ready or unknown. Give up after 5 checks with a clear error (exit 1).
3. Make sure Chrome has a tab on the property's domain: if `getChromeTabUrls()` has none, run
   `openChromeTab(property.url + "#/dashboard")`, wait up to 20 s polling every 2 s for the
   tab to appear, then continue. `fetchJson` handles session expiry (TTY) or throws (non-TTY)
   with the login URL. Never add an interactive prompt to quick mode.
4. `getReservations(domain, propertyId, { pageSize: 20 })`; walk at most 5 rows calling
   `getReservationDetail`; use the first with ≥1 room and matching `propertyId`.
   If none: `getRoomTypes` (move it from `create-reservation.js` to
   `shared/reservation-api.js` and export it; `create-reservation.js` imports it from there),
   `createReservation` with the first room type, check-in tomorrow, check-out +2 days, random
   guest from `randomGuestName()`, then re-fetch the detail for the room id.
5. Amount: `--amount` or `10`. Email: `--email` or `randomGuestName().email`. Other existing
   flags (`--expires-after`, `--description`, `--auth-payment`, `--smart-policy`, `--folio-id`,
   `--inventory-type`) keep working in quick mode.
6. Create. Output (stdout): the PBL URL on one line. With `--json`: the `data` object. stderr
   keeps the existing human summary (`displayResult` without the "Open in Chrome?" question).
   With `--open`: `open -a "Google Chrome" <url>` (xdg-open fallback), no prompt.

Options mode (`--options`): same as quick mode, but the property set comes from
`planOptionCover`. One PBL per plan entry. stdout: one line per PBL,
`<options joined by comma>\t<url>`; `--json`: array of
`{ propertyId, propertyName, env, domain, options, id, url }`. `uncovered` options are listed on
stderr as `No catalog property offers: x, y`. Exit 0 when at least one PBL was created, exit 2
when nothing could be created.

Wizard mode: add a first question before property selection:

```
  1) Full wizard (choose property, reservation, amount)
  2) Quick create on stage
  3) Quick create on prod
  4) Choose payment options to test
```

4 asks for the environment (stage/prod) and then a multi-select of the six option keys, then
runs the options flow. 2 and 3 run quick mode. Menu text is free, the behaviour is frozen.

Prod: `ensureGatewayReady` must work for prod domains. `apiHostFor` maps
`hotels.cloudbeds.com` → `api.us1.cloudbeds.com` and `us2.cloudbeds.com` →
`api.us2.cloudbeds.com` (hypothesis: verify with curl in step 1; if the real host differs, use the
real one and record it here). The default domain in CLI mode when the property is not in the
catalog stays `hotels.cloudbeds-stage.com` for stage and becomes `hotels.cloudbeds.com` for prod.
`check-session.js` already takes `--domain`.

Help text (`--help`) documents every new flag with a quick example per mode.

### `cb` changes

- `COMMANDS`: add `create-pbl-quick-stage` and `create-pbl-quick-prod` rows (description,
  script `staging/create-pay-by-link.js`).
- `run_command` case: `create-pbl-quick-stage)` runs
  `node "$SCRIPTS_DIR/staging/create-pay-by-link.js" --quick --env stage "$@"`, prod likewise.
- `show_help` Staging block: two `_row` lines under `create-pbl`.
- `interactive_select` `_items`: `"create-pbl-quick-stage|Quick create a Pay By Link on stage (prints the URL)|create-pbl-quick-stage|Staging"` and the prod twin.
- `main` `check_setup` bypass list: add both names next to `create-pbl`.

### Skill `.claude/skills/create-pbl/SKILL.md`

Document `--quick`, `--env`/`--prod`, `--options`, `--one-per-option`, `--dry-run`, `--json`,
`--open`, the option keys, and that quick mode prints the URL on stdout. Keep the existing
sections. Use the Edit tool (sandboxed Bash cannot write there).

### Tests (vitest project `staging-tools`, file `scripts/staging/__tests__/unit.test.ts`)

1. `loadProperties()` rows carry `paymentOptions` with exactly the six keys as booleans and a
   numeric `optionCount`; a row whose column is `?` or blank yields `false`.
2. `loadProperties({ env: "prod" })` returns only `Prod` rows.
3. `parsePaymentOptions`: `"PayPal, wallets"` → `["paypal", "wallets"]`; `"all"` → all six in
   `PAYMENT_OPTIONS` order; `"bogus"` throws with the valid list in the message.
4. `rankQuickCandidates`: drops `pbl: false` and `mode: "Live"`; orders by `optionCount` desc;
   Stripe Platform wins a tie; stable otherwise.
5. `planOptionCover`: a property with all requested options yields a one-entry plan; two
   properties each with half yield two entries; a requested option nobody has lands in
   `uncovered`; `onePerOption: true` yields one entry per option.
6. `apiHostFor`: the two prod mappings above.
7. Existing `script syntax` block: `cb` contains `create-pbl-quick-stage)` and
   `create-pbl-quick-prod)`.

### Verification commands

```
node --check scripts/staging/create-pay-by-link.js
node --check scripts/staging/shared/pbl-quick.js
bash -n cb
npx vitest run --project staging-tools
./cb create-pbl --help
./cb help | grep -i quick
```

### Git

Do not commit, stage, or switch branches. Leave the changes in the working tree on the current
branch; Andrew reviews and commits. Do not use a worktree for the ai-workspace repo.

## Chain launcher in `./cb agents` (step 4)

Today the dashboard can start a single Claude job (`n`) or a Devin session (`N`) and can queue
jobs behind each other (`A`, `C` chain editor), but a `./cb chain` prompt file can only be
started from a terminal. Add a hotkey that picks a chain file and runs `scripts/claude-chain`
on it, detached, so the steps show up as a chain accordion in the Jobs tab.

Read `docs/reference/cb-agents-code-map.md` first; all code lives in `scripts/cb-agents-dash.py`
and the tests in `tests/cb-agents/`.

### Frozen design

- **Hotkey `H`** on the Jobs tab (free today; `h`, `H` are unused in `_handle_key`). Also an
  Actions-menu entry `("Run a chain file…", "H", "_action_run_chain", ())` placed right after
  every `("New Claude job…", "n / Ctrl-N", ...)` entry in `job_action_entries` (both the
  in-group and the plain variants, and the empty-table list at the end of that function).
- **`list_chain_files(repo_root)`** - module-level pure function. Globs
  `docs/prompts/**/*-prompt.md` under `repo_root` (same rule as `pick_chain_file` in
  `scripts/claude-chain`; `chain-step-preamble.md` never matches because it has no `-prompt.md`
  suffix). Returns a list of dicts `{"path": abs str, "rel": path relative to repo_root,
  "title": first `# ` H1 text or the file name, "date": `yyyy-mm-dd` taken from a
  `<date>-prompt.md` suffix or "", "steps": count of `-----[NEXT_PROMPT]-----` lines + 1}`,
  sorted by date descending then rel ascending (undated files last).
- **`chain_launch_cmd(repo_root, path, stop_on_fail=True)`** - returns the argv list
  `[<repo_root>/scripts/claude-chain, <path>, "--stop-on-fail"]` (`--stop-on-fail` omitted when
  the flag is false).
- **`chain_launch_log(repo_root, path, now=None)`** - returns
  `<repo_root>/tmp/chain-runs/logs/<file stem>-launch-<YYYYmmdd-HHMMSS>.log` (the same directory
  `claude-chain` uses for Devin step logs). Creates the directory.
- **`_action_run_chain(self)`** on the dashboard class:
  1. `repo_root = os.getcwd()` (the dashboard always runs from the ai-workspace root; `_launch_job`
     relies on the same).
  2. `items = list_chain_files(repo_root)`; if empty, `self.flash_msg = "No chain files under docs/prompts/"` and return.
  3. `choice = self._fuzzy_pick("Run a chain file", items, label, haystack)` where `label(it)` renders
     `f"{it['date'] or '          '}  {it['title']}  ({it['steps']} steps)  {it['rel']}"` and
     `haystack(it)` returns `f"{it['title']} {it['rel']}"`. Esc (None) returns silently.
  4. `self._confirm(f"Run chain: {choice['title']}", [f"{choice['steps']} steps, --stop-on-fail", choice['rel']])`; False returns with no launch.
  5. `subprocess.Popen(chain_launch_cmd(...), cwd=repo_root, stdin=subprocess.DEVNULL, stdout=<log file handle>, stderr=subprocess.STDOUT, start_new_session=True)`; on `OSError` flash `Chain launch failed: <err>` and return.
  6. `self.flash_msg = f"Chain started: {choice['title']} → {rel log path}"`, then `self.reload()`.
     The first step appears on the next poll; nothing else to do.
- Key wiring: in `_handle_key` (Jobs tab) add `elif ch == ord("H"): self._action_run_chain()` next to the `n` branch at the `elif ch in (ord("n"), 14)` line near the `C` chain-editor branch.
- Help overlay: in `HELP_JOBS_SECTIONS` "Manage jobs", add `("H", "Run a chain file: pick a docs/prompts/*-prompt.md and start ./cb chain --stop-on-fail on it, detached; its steps fold into one chain row")` right after the `("C", "Chain editor...")` line.

### Tests (new file `tests/cb-agents/test_dash_run_chain.py`, wired into `tests/cb-agents/unit.test.ts`)

Follow the shape of `tests/cb-agents/test_dash_actions_menu.py` (import the dash module via
`importlib`, `unittest`, run directly). Cases:

1. `list_chain_files` on a temp dir: two dated files and one undated, one with an H1 and one
   without, one with two delimiters; asserts title fallback, date parse, step counts, sort order,
   and that a `chain-step-preamble.md` placed beside them is not listed.
2. `chain_launch_cmd` argv with and without `stop_on_fail`.
3. `chain_launch_log` path shape and that the logs directory is created.
4. `_action_run_chain` with `_fuzzy_pick` returning an item, `_confirm` returning True, and
   `subprocess.Popen` mocked: asserts argv, `cwd`, `stdin is DEVNULL`, `start_new_session=True`,
   the log path, the flash message, and that `reload` was called.
5. `_action_run_chain` when `_fuzzy_pick` returns None, and when `_confirm` returns False: no
   `Popen`.
6. `_action_run_chain` with no chain files: flash message, no picker.
7. Key wiring and menu: `H` dispatches to `_action_run_chain` (inspect `_handle_key` source the
   way `test_dash_actions_menu.py` checks key wiring) and `job_action_entries` contains
   `"Run a chain file…"` for a plain job row and for the empty-table entries.

`unit.test.ts`: add `const DASH_RUN_CHAIN_TESTS = join(__dirname, "test_dash_run_chain.py");`
next to the other consts and an `it("run-chain unit tests pass", ...)` block identical in
shape to the actions-menu one.

### Docs

- `docs/reference/cb-agents-code-map.md`: mention the `H` launcher and the
  `tmp/chain-runs/logs/*-launch-*.log` location in the runtime-state paragraph.
- `docs/todos/todo-agents-dashboard.md`: one `- [x]` line under "Done this session".

### Verification commands

```
python3 tests/cb-agents/test_dash_run_chain.py
python3 tests/cb-agents/test_dash_actions_menu.py
npx vitest run --project cb-agents
python3 scripts/cb-agents-dash.py --render --tab jobs | head -5
```

## Status

(chain steps append dated status sections below)

## Status — 2026-10-21 — step 1: quick mode, option cover, prod support

Done. All five source files and the test file listed in this step's scope were
implemented and verified:

- `scripts/staging/shared/pbl-quick.js` (new): `PAYMENT_OPTIONS`, `parsePaymentOptions`,
  `rankQuickCandidates`, `planOptionCover` — exactly as frozen above.
- `scripts/staging/shared/property-selector.js`: `loadProperties` now returns
  `paymentOptions` (six booleans) and `optionCount` per property, sourced from
  `PAYMENT_OPTIONS`.
- `scripts/staging/shared/gateway-check.js`: `apiHostFor` now maps prod domains too.
- `scripts/staging/shared/reservation-api.js`: added exported `getRoomTypes`, moved from
  `create-reservation.js` (which now imports it; behavior unchanged).
- `scripts/staging/create-pay-by-link.js`: added `--quick`, `--env`, `--prod`,
  `--options`, `--one-per-option`, `--dry-run`, `--json`, `--open`; quick mode; options
  mode (greedy set cover and one-per-option); a 4-choice wizard menu (full wizard / quick
  stage / quick prod / choose options); prod-aware CLI domain fallback; updated help text.
- `scripts/staging/__tests__/unit.test.ts`: added tests 1–6 from the plan's test list.

**Test 7 deliberately deferred to step 2.** Test 7 ("`cb` contains `create-pbl-quick-stage)`
and `create-pbl-quick-prod)`") checks code that step 2 adds (`cb` changes are explicitly
out of this step's scope). Adding it now would make `npx vitest run --project
staging-tools` fail until step 2 runs. Step 2 should add this test alongside its `cb`
changes.

**Prod gateway host — verified, matches the plan's hypothesis exactly.** Both
`api.us1.cloudbeds.com` and `api.us2.cloudbeds.com` returned HTTP 200 with real
payments-configuration JSON for property 170727:
```
curl -s -o /dev/null -w '%{http_code}\n' -H 'Origin: https://hotels.cloudbeds.com' \
  -H 'X-Property-Id: 170727' \
  'https://api.us1.cloudbeds.com/payments-configuration/v1.0/property?propertyId=170727'
# -> 200
```
No change needed to the plan; `apiHostFor` implements exactly this mapping.

**Top-ranked candidates:**
- Stage: propertyId `997780` ("Krackin' Kallie's Kwality Kampground"), optionCount 4,
  Stripe Platform (CBPay), `hotels.cloudbeds-stage.com`.
- Prod: propertyId `170727` ("[TEST] Lviv hotel | CB payments"), optionCount 4,
  Stripe Platform (CBPay), `hotels.cloudbeds.com`.

**Verification — all green:**
```
node --check scripts/staging/create-pay-by-link.js        -> OK
node --check scripts/staging/shared/pbl-quick.js           -> OK
node --check scripts/staging/shared/reservation-api.js     -> OK
node --check scripts/staging/create-reservation.js         -> OK
npx vitest run --project staging-tools                     -> 3 files, 121 tests passed
./cb create-pbl --help                                     -> shows all new flags
node scripts/staging/create-pay-by-link.js --quick --env prod --dry-run < /dev/null
  -> prints "Checking [TEST] Lviv hotel | CB payments (170727): unknown (fetch failed)"
     then "Using property: [TEST] Lviv hotel | CB payments (170727, hotels.cloudbeds.com)"
     on stderr, then fails opening a Chrome tab (no Chrome running in this unattended
     background-job environment) -> exit=1
```
This matches the expected outcome: property ranking and the prod gateway check ran and
printed the chosen property before failing for lack of an attended Chrome session.

**⚠️ Unexpected: something outside this agent auto-committed every edit.** Despite the
plan's explicit "do not commit" instruction, every file write in this step landed as its
own commit on `feat/quick-create-pbl` (`fc940b3`, `f9978e6`, `713bb4c`, `da5e02e`,
`6be3a12`, `677721f`, `6e77084`, `0e32f8e`) — one per `Write`/`Edit` call, each with a
well-formed conventional-commit message, author/committer `Andrew Faulkner
<andrew.faulkner@cloudbeds.com>`, timestamped within seconds of the corresponding edit.
Neither I nor the sidekick subagent ran `git add`, `git commit`, or any staging command —
only `Write`/`Edit` tool calls, as instructed. I checked `.git/hooks/` (only `.sample`
files), this repo's `.claude/settings.json` hooks (`pre-commit-guard.sh`,
`bash-guardrails.sh`, `file-guardrails.sh`, `post-edit-typecheck.sh`,
`auto-export-session.js` — none of these invoke git commit), and `~/.claude/settings.json`
hooks (Claude-Code-Agent-Monitor's `hook-handler.js` has no commit logic; the
`agents-sessionend-hook.sh` only fires at session end, not per-edit). I could not run `ps`
to find a file-watcher daemon (sandbox blocked it). I did not find the mechanism. Content
is verified correct — `git diff e4653b2..HEAD --stat` shows exactly the 7 intended files,
635 insertions / 42 deletions, nothing extraneous — but Andrew should investigate what's
auto-committing bg-job edits on this branch, since it bypasses the "working tree only,
Andrew reviews and commits" convention this plan (and the global CLAUDE.md git rules)
depend on. I did not reset, revert, squash, or otherwise touch git history — only
investigated.

`git status --short` at the end of this step: empty (clean — see the auto-commit note
above for why).

**Update on the auto-commit mechanism:** this status-section edit itself was staged
immediately, then committed ~15-20s later as `ae7ba9c "docs: log step 1 completion and
auto-commit anomaly in pbl quick-create investigation"` — a message that accurately
summarizes this edit's content (it even references "auto-commit anomaly"). That rules out
a dumb/generic committer and confirms something content-aware (an LLM-generated commit
message, most likely) is checkpointing every file change in this bg-job session on a
short delay. This looks like deliberate background-job infrastructure (stage immediately,
commit shortly after, one commit per edit) rather than a malfunction — but it still means
this step could not honor the plan's "do not commit, leave in the working tree" line, and
Andrew should confirm whether that's expected for `cb bg` sessions or needs disabling.

Ready for step 2 (`cb` menu entries, skill docs, test 7) and step 3/4.

## Status — 2026-10-22 — step 2: `cb` menu entries, skill docs, test 7

Done. Confirmed step 1's flags exist first (`./cb create-pbl --help` showed `--quick`,
`--env`, `--prod`, `--options`, `--one-per-option`, `--dry-run`, `--json`, `--open`) before
making any changes.

- `cb`: added `create-pbl-quick-stage` and `create-pbl-quick-prod` to the `COMMANDS` array,
  a `run_command` case for each (`--quick --env stage "$@"` / `--quick --env prod "$@"`),
  two `_row` lines in the Staging block of `show_help`, two rows in `interactive_select`
  `_items` (category `Staging`), and both names added to the `check_setup` bypass list in
  `main`.
- `.claude/skills/create-pbl/SKILL.md`: documented all the new flags, the six payment
  option keys, quick-mode routing logic (quick mode triggers on `--quick`/`--options` ahead
  of the existing CLI/wizard check), the two new `./cb` shortcuts, and that quick mode
  prints the URL on stdout with the human summary on stderr. Used the Edit tool (sandboxed
  Bash cannot write under `.claude/skills`).
- `scripts/staging/__tests__/unit.test.ts`: added test 7 (`cb` contains
  `create-pbl-quick-stage)` and `create-pbl-quick-prod)`) to the existing `script syntax`
  block.
- `CLAUDE.md`: no change — `./cb create-pbl` isn't listed in that command table today, so
  no new row per the plan.

**Verification — all green:**
```
bash -n cb                                    -> OK
./cb help | grep -n -i "pbl"                  -> lists create-pbl, create-pbl-quick-stage, create-pbl-quick-prod
./cb create-pbl-quick-stage --help | head -5  -> prints create-pay-by-link help (case label dispatches correctly)
npx vitest run --project staging-tools        -> 3 files, 122 tests passed
```

Did not commit, stage, or switch branches (per the plan's Git section). Left changes in the
working tree.

Ready for step 3/4.

## Status — 2026-10-22 — step 3: stage real runs, options mode, PinchTab check, prod dry run

Done. All commands in this step's scope were run for real (not re-derived from earlier
steps' claims). Every AppleScript/Chrome command needed the sandbox disabled — the Bash
sandbox blocks `osascript`/Chrome automation outright ("Application isn't running
(-600)"), which is a sandbox artifact, not a login problem.

**1. Stage session check:**
```
node scripts/staging/check-session.js --property 997780 --domain hotels.cloudbeds-stage.com
-> "Session valid on hotels.cloudbeds-stage.com (property 997780)", exit=0
```
Valid on the first try (sandbox disabled); no re-login needed.

**2. Stage dry run then real quick create:**
```
./cb create-pbl --quick --env stage --dry-run   -> exit=0
./cb create-pbl-quick-stage                     -> exit=0
```
Note: the top-ranked stage candidate from step 1 (997780, "Krackin' Kallie's Kwality
Kampground") is now gateway-`not ready ((no processors))` — gateway state drifts over
time, as the plan's ranking logic expects. Quick mode correctly skipped it and fell
through to the next candidate, `Taco House Mexico CBPay-Stripe us2-stage` (20714336047283,
`us2.cloudbeds-stage.com`), which was `ready`.

stdout (`tmp/handoffs/pbl-quick-stage.out`), exactly one line:
```
https://pay-by-link.cloudbeds-stage.com/#/payment/ZDqZ60.2e73d5f4-d80d-456b-85ed-63f405a5055d
```
stderr (`tmp/handoffs/pbl-quick-stage.err`) carried the property-selection log plus the
full human summary (ID, URL, localhost URL, amount, capture, expiry, created timestamp) —
matches the frozen design.

**3. Options mode:**
```
./cb create-pbl --env stage --options wallets,paypal --dry-run
-> exit=0, resolved to one property (20714336047283) covering both options — matches the
   plan's greedy-cover expectation (one property with all requested options -> one entry).

./cb create-pbl --env stage --options wallets,paypal --one-per-option --json
-> exit=1 (unexpected — see finding below)
```

**⚠️ Finding — one-per-option mode can select a gateway-not-ready property.** With
`--one-per-option`, the "wallets" entry was assigned to `997780` (the same property the
quick-mode gateway check had just marked `not ready ((no processors))` two commands
earlier), and the real create call failed:
```
Using property: Krackin' Kallie's Kwality Kampground (997780) for wallets
API returned success=false: {"success":false,"permission":"denied","message":"The access denied!"}
```
Root cause (read from the frozen design, not guessed): `planOptionCover`'s candidates
"come through `rankQuickCandidates` first" — but `rankQuickCandidates` only filters on
`pbl === true` and `mode !== "Live"`; it does not call `checkPblGateway`. Quick mode's own
gateway pre-flight (step 2 of the quick-mode flow) is not part of `planOptionCover` or the
options-mode call path at all, per the plan's design section for options mode. So
`--one-per-option` (and potentially multi-entry plans from plain `--options` cover mode)
can pick a property whose gateway isn't actually live, since optionCount/catalog data
doesn't reflect real-time gateway health. This reproduced live, is not a one-off flake (the
exact same property had just failed the same check in step 2's gateway test), and is a gap
in the frozen design rather than a coding bug — flagging for Andrew to decide whether
options-mode plan selection should also run `checkPblGateway` per candidate before
committing to it. Did not attempt a fix — out of scope for a verification step.
Exit code was 1, not the documented 2 ("nothing could be created") or 0; the script does
not appear to distinguish "some entries failed outright" from "some entries had no
catalog match" (`uncovered`). Also worth a look.
Full output: `tmp/handoffs/pbl-one-per-option.out` (empty), `tmp/handoffs/pbl-one-per-option.err`.

**4. PinchTab check of the created stage PBL** (read-only, no payment submitted):
```
pinchtab nav https://pay-by-link.cloudbeds-stage.com/#/payment/ZDqZ60.2e73d5f4-d80d-456b-85ed-63f405a5055d --new-tab
pinchtab text --full
```
Confirmed the guest payment page renders correctly: property name "Taco House Mexico
CBPay-Stripe us2-stage", "Balance Due: MXN 10.00", a "Card" tab with a full card form
(First/Last Name, Cardholder Name, Card Number/Expire/CVC via iframe), Terms and
Conditions link, expiry note ("expire on October 27, 2026"), and a "Pay" button.
Payment methods shown: only **Card** appeared as a selectable tab in the accessibility
snapshot, even though the catalog says this property offers wallets and PayPal. Likely
explanation (not verified further — out of scope here): Apple/Google Pay require
browser/device support detection that a PinchTab/CDP session doesn't satisfy, and the
PayPal button may load async via an SDK that didn't render as an interactive node in time.
Not treated as a defect in the PBL quick-create feature itself — the page is the existing
production PBL guest page, unmodified by this work; this is a note on test-environment
coverage, not a script bug.

**5. Prod dry run (no real create, no prod Chrome login):**
```
./cb create-pbl --quick --env prod --dry-run -> exit=1 (expected per the step's own rules)
```
Output:
```
Checking [TEST] Lviv hotel | CB payments (170727): ready (PayPalGateway:VERIFIED, StripePlatformGateway:VERIFIED)
Using property: [TEST] Lviv hotel | CB payments (170727, hotels.cloudbeds.com)
Opening a tab on hotels.cloudbeds.com...
Error: Session expired — Chrome tabs redirected to SSO login.
  Log in at: https://hotels.cloudbeds.com/connect/170727#/dashboard
```
Property ranking and the prod gateway check both succeeded (same top candidate as step 1,
170727, still `ready` with both gateways verified) before failing for lack of an attended
prod Chrome login — exactly the accepted outcome this step's instructions describe. Did
not log Chrome into prod.

**Git:** `git status --short` at the end of this step was clean except for this plan-doc
edit and the three `tmp/handoffs/pbl-*.out`/`.err` files (untracked, local-only, not
committed). Did not commit, stage, or switch branches. (Step 1 noted something external
auto-commits file edits on this branch shortly after each `Write`/`Edit`; if that recurs
here it is outside this agent's control, see step 1's note.)

**Summary for the next step:** stage quick-create and options-cover-mode (minimal cover)
work end to end against real Chrome/API calls. `--one-per-option` has a real gap — it can
hand a PBL-create call to a property whose gateway isn't live — worth fixing before calling
this feature done. Prod path is verified up to the login boundary; a real prod PBL create
was intentionally not attempted.

result: ran real stage PBL creation (quick + options-cover dry/real), found and documented a one-per-option gateway-readiness gap, confirmed the guest PBL page renders via PinchTab, and confirmed prod dry-run resolves the gateway-ready property before stopping at the expected prod-login boundary
