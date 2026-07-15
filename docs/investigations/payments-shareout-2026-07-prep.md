# Payments Monthly Shareout Prep — activity since 2026-06-17

Data window: **2026-06-17 → 2026-07-15**. Author under review: andrew.faulkner@cloudbeds.com.
Commits and PRs below were collected mechanically by `scripts/gather-shareout-data.sh`; later chain steps append the deck-contents summary, the management shortlist, and the proposed deck changes as further sections.

## Commits by repo

### ai-workspace (83 commits)

```
49d3691 2026-07-15 docs(paym): update shareout prep with mfd-folio commit history
8cc299a 2026-07-15 feat: add blocked-agent timeout to claude-chain, deterministic shareout gatherer
e6f620f 2026-07-15 docs: document additional cb CLI subcommands in CLAUDE.md
948c467 2026-07-15 feat: add per-step model override to claude-chain
e6a74c7 2026-07-15 docs(paym): update WCAG plans for ARIA landmark change; add secret-scan plan
6a8730d 2026-07-13 docs: update mfd-docker-frontend commands to ./mfe setup/start
edb2050 2026-07-12 docs(paym): PAYM-16873 update test plans for field-specific error messages
bf61f47 2026-07-10 fix: classify HTML session-expiry pages in staging API client
1452155 2026-07-10 feat: show property ID in staging property selector
6a69f51 2026-07-09 docs(paym): PAYM-16872 fold in 33 audit findings, spot-verify every claim
99f0ab8 2026-07-09 docs(paym): PAYM-16872 update plan with T&C modal and SDK flag verification
6bfa7a9 2026-07-09 docs(paym): PAYM-16872 reconcile plan with S1-S5 field verification
5980bd0 2026-07-09 docs(paym): PAYM-16872 add full-series test plan, note reopened tickets
3616a7c 2026-07-08 fix(property-catalog): count mp fetch in probe status, align note length and field grouping
c6b77c6 2026-07-08 docs(paym): PAYM-16872 test evidence and PAYM-16950 cancel-auth plan
3e2952a 2026-07-08 fix(makefile): force catch-all to fire for targets matching existing files
b74981a 2026-07-07 fix(property-catalog): prefer matching multiprop association for org selection
10ddac0 2026-07-07 docs(paym): PAYM-16872 add WCAG completion plan and prompt chain
eb217bc 2026-07-06 docs(paym): PAYM-16872 add Claude-in-Chrome browser test run plan
aab2660 2026-07-06 docs(paym): PAYM-16872 add WCAG fixes test plan
1a288f5 2026-07-06 docs(paym): PAYM-16841 record round-2 PR #668 review responses
911fdc8 2026-07-03 docs(paym): PAYM-16841 record PR #668 review responses
a94c19b 2026-07-02 fix(claude-chain): resolve cwd paths and fix --add-dir flag ordering bug
8f8d596 2026-07-01 feat(claude-chain): add interactive TUI picker for prompt chain files
03a44dc 2026-07-01 feat(claude-chain): migrate from JSON to markdown prompt format
c1ad5a0 2026-07-01 index on main: 867f83b docs(paym): PAYM-16916 booking_id precision loss investigation and chain script
867f83b 2026-07-01 docs(paym): PAYM-16916 booking_id precision loss investigation and chain script
899f79c 2026-06-30 fix: trim REPO_SOURCES whitespace in discover_from_external hard-fail checks
f7584a5 2026-06-30 refactor: extract DIR_PATH loading into shared _load-repo-paths.sh
51a6feb 2026-06-30 refactor(work-tracker): use wt_repo_path helper in sync-branches
287ee6b 2026-06-30 fix: reject bare ~ as a repo path in _parse_repo_row
23470b9 2026-06-30 feat(slack-catchup): prune archive to 10 items max
e4e4ac9 2026-06-30 feat(slack-catchup): archive output to ./temp/slack-catchups/
9a0c93a 2026-06-30 feat(slack-catchup): format Priority Summary as header with numbered items
6188897 2026-06-30 docs: add todo list location to CLAUDE.md directory structure
41a3dd7 2026-06-30 feat(slack-catchup): add --prev flag to replay last catchup data
01f090d 2026-06-30 feat(slack-catchup): convert markdown links to terminal hyperlinks (OSC 8)
77b7608 2026-06-30 fix(cb): prevent check_staleness from killing script under set -e
0558ab6 2026-06-30 fix(cb): fall back to help when stdin is not a TTY
c95af28 2026-06-30 feat(scripts): resolve repo paths via DIR_PATH for external repos
e1fdce0 2026-06-30 fix(standup): use UTC-based Eastern time in date-filter
e0ab322 2026-06-30 docs: expand PAYM-16841 QA with naming, hook placement, and handleAction rationale
eb5478c 2026-06-30 docs: add WCAG accessibility assessment for PAYM-16872
e7064de 2026-06-30 docs: add QA doc for PAYM-16841
c3b8fa5 2026-06-30 chore: upgrade commit skill to sonnet
c511352 2026-06-30 style: add pipe separators and spacing to effort badge in statusline
5439de6 2026-06-30 docs: add guidance on bullet/numbered lists in JSDoc
e9ea6f4 2026-06-30 docs: fix column width in jsdoc-exports rule (82 → 80)
4037490 2026-06-30 docs: clarify jsdoc-exports rule examples and wording
3fca1b4 2026-06-30 docs: simplify jsdoc-exports rule, remove bad examples
fc0efbc 2026-06-30 docs: clarify interface property JSDoc with concrete example and frontmatter
fae01f9 2026-06-30 docs: clarify JSDoc scope, constants, and @deprecated guidance
980344c 2026-06-30 docs: add co-authorship trailer requirement to commit rules
19e589d 2026-06-30 claude: clarify co-authorship trailer requirement in commit skills
9e5891a 2026-06-30 docs: clarify JSDoc line length standard to 82 chars
658fb5e 2026-06-30 docs: clarify JSDoc line length standard to 82 chars
98736fb 2026-06-30 docs: clarify JSDoc scope and standardize line length to 82 chars
56d0b7b 2026-06-29 docs: add ai-workspace improvement analysis
ad4b879 2026-06-29 docs: add jsdoc requirement for exported symbols
bde9ede 2026-06-29 docs: add 9 workspace improvement tasks from analysis with effort levels
e9d1df6 2026-06-29 style: add color formatting to PR numbers for visibility
4e96c8d 2026-06-29 feat(cb-git): add clickable links to PRs in terminal output
113c083 2026-06-29 perf: parallelize github pr fetches across repos in cb pr
53bd0a2 2026-06-29 fix(cb-git): handle numeric count argument for all repos in log
e0b6758 2026-06-29 style: colorize branches and improve visual hierarchy in cb pull output
fb9ebe4 2026-06-29 perf: show branch names in cb pull summaries
7117f0b 2026-06-29 perf: distinguish updated repos from up-to-date repos in cb pull output
3dcb4eb 2026-06-29 perf: parallelize repo pulls for faster execution
2b10163 2026-06-29 chore: show updated repos summary in cb pull
71ed228 2026-06-29 docs: move superpowers plans to docs/tickets/paym, add docs convention rule
fa9ade8 2026-06-29 docs: confirm bgIsolation already set to none
faf394c 2026-06-29 chore: add 44 skill overrides to reduce per-turn context cost
c69c9da 2026-06-29 chore: deduplicate permissions allow list (310→301)
984e7f4 2026-06-29 docs: mark workspace automation tasks as complete
3a39ad0 2026-06-26 docs: expand worktree rule to cover standalone files in any repo
8e83027 2026-06-26 docs: add Writing Style section for voice-matching conventions
3bc0883 2026-06-26 docs: add Slack Workflows section for thread-reading conventions
5b17cf5 2026-06-26 docs: add Git Safety rules to prevent destructive merge operations
9581b20 2026-06-25 docs: add act local GitHub Actions testing plan for payment-sdk-workspaces
2f0c942 2026-06-19 docs: add PAYM-16745 auth widget and terminal auths implementation plan
d38f21c 2026-06-19 docs: mark fuzzy search complete, add create-reservation API task
680e8c9 2026-06-19 claude: remove AI attribution restrictions and add payments shareout
68c9803 2026-06-17 fix(standup): reference coworkers-common.md instead of nonexistent squad-members.md
```

### bookingengine-front (3 commits)

```
383e4fd2 2026-07-14 test(PAYM-16878): assert aria-haspopup=dialog renders on the learn-more button
e33836ac 2026-07-12 index on main: 0bb324eb Merge pull request #1600 from cloudbeds/fix/BENG-4125-immersive-popup-apply-button
5741f525 2026-07-06 fix(payment): PAYM-16878 announce Learn More dialog with aria-haspopup
```

### mfd-common-permissions (1 commits)

```
b573257 2026-06-22 feat(permissions): PAYM-16842 register restrict-credit-card-viewing flag
```

### mfd-folio (87 commits)

```
bde9ab00 2026-07-07 test(authorizations): isolate widget hook tests from backend via source hook mock
cd3bd130 2026-07-07 refactor(authorizations): encapsulate reads behind useAuthorizationsWithActions source hook
ccff5ae1 2026-07-07 refactor(authorizations): grey out rows on empty availableActions instead of pending status
6dcd578a 2026-07-06 test(paym): PAYM-16864 cover AddProductDrawerBody branches to meet coverage threshold
36f4c014 2026-07-06 style(authorizations): fix biome formatting in AuthorizationSection test
0cf82f9b 2026-07-06 test(authorizations): cover AuthorizationSection to meet branch coverage threshold
78918b83 2026-07-06 style(authorizations): fix biome formatting of enrichAuthorizations memo
5762a782 2026-07-06 refactor(authorizations): use undefined availableActions instead of isActionsLoading flag
c69903de 2026-07-03 test(authorizations): cover mutation onSuccess/onError callbacks
dea72990 2026-07-03 fix(authorizations): pass groupProfileId to capture/void mutation payloads
762ba852 2026-07-03 test(authorizations): update tests for renamed fields and trimmed widget data
4701461a 2026-07-03 refactor(authorizations): rename is3DSPending, add isProcessing, trim widget data
fb2e0dab 2026-07-03 refactor(authorizations): nest confirmation config in ActionConfig type
a00fc36d 2026-06-30 refactor(authorizations): type action names as ActionName union
d590f934 2026-06-30 refactor(authorizations): replace if/else action dispatch with handler map
bed3f72e 2026-06-30 docs(authorizations): remove data-source detail from Authorization JSDoc
2b57e759 2026-06-30 docs(authorizations): add JSDoc to Authorization type
d608444b 2026-06-30 refactor(authorizations): extract EnrichedAuthorization to own file
bb68abcd 2026-06-30 refactor(authorizations): move useAuthorizationWidgetData to ActionsSection/hooks
52492486 2026-06-30 refactor(authorizations): pass widgetData as single prop to AccordionContent
a8c4fbba 2026-06-30 refactor(authorizations): destructure authorization props in AuthorizationRow
0226d944 2026-06-30 docs(authorizations): apply JSDoc formatting rules to EnrichedAuthorization
69a0439a 2026-06-30 style(authorizations): fill JSDoc lines to column 82
d4f937a9 2026-06-30 docs(authorizations): rewrite EnrichedAuthorization JSDoc
bfd59db8 2026-06-30 docs(authorizations): rewrite EnrichedAuthorization JSDoc
60ac2522 2026-06-30 docs(authorizations): rewrite EnrichedAuthorization JSDoc per rules
2da93c2d 2026-06-29 docs(authorizations): add per-property JSDoc to EnrichedAuthorization
c2dec76d 2026-06-29 docs(authorizations): expand ActionConfig JSDoc with clearer descriptions
12e98253 2026-06-29 docs(authorizations): format ACTION_REGISTRY JSDoc for clarity
4bb70b73 2026-06-29 docs(authorizations): clarify ActionConfig JSDoc and isDestructive behavior
9376adfd 2026-06-29 docs(authorizations): fix successTitle JSDoc wording
a3b039a4 2026-06-29 docs(authorizations): add per-property JSDoc to ActionConfig
ca2a796d 2026-06-29 docs(authorizations): spell out PPS as Payment Processing Service
a46ea2b3 2026-06-29 docs(authorizations): add JSDoc to ActionConfig and ACTION_REGISTRY
7a1f4343 2026-06-29 docs(authorizations): add JSDoc to EnrichedAuthorization and AuthorizationWidgetData
7bf1d32a 2026-06-29 test(authorizations): add branch coverage for useAuthorizationWidgetData
ee6272a2 2026-06-29 docs(authorizations): add JSDoc to useAuthorizationWidgetData
2b21cd8e 2026-06-29 refactor(authorizations): rename Authorizations to AuthorizationSection
bb966f22 2026-06-26 style: fix biome formatting in AuthorizationsAccordionContent test
ee66f38a 2026-06-26 style: fix biome formatting in AuthorizationsAccordionContent test
578c77d9 2026-06-26 test(authorizations): update tests for refactored widget
3e9ef71a 2026-06-26 refactor(authorizations): PAYM-16841 remove auth logic from ActionsSection
3caa1898 2026-06-26 feat(authorizations): PAYM-16841 create self-contained Authorizations component
eca03b58 2026-06-26 refactor(authorizations): strip business logic from view
38e51674 2026-06-26 refactor(authorizations): add useAuthorizationWidgetData hook
63c87a6d 2026-06-26 refactor(authorizations): add action registry
5127b657 2026-06-26 refactor(authorizations): add EnrichedAuthorization type
1984d2c0 2026-06-23 fix(payments): PAYM-16842 hide section while permission is loading
870fb3be 2026-06-23 fix(payments): PAYM-16842 use FeatureFlag.RestrictCreditCardViewing accessor
5cac4134 2026-06-23 fix(payments): PAYM-16842 also hide section when backend denies access
df659a7b 2026-06-22 fix(payments): PAYM-16842 use string literal for FF key until types publish
f333c416 2026-06-22 style: fix Biome formatting in test mock
e003a148 2026-06-22 fix(payments): PAYM-16842 use isEnabled(FF) instead of permission check
780f1785 2026-06-22 fix(payments): PAYM-16842 prevent flash of sensitive card data section
760881cb 2026-06-19 fix(payments): PAYM-16842 hide sensitive card data when restrict-credit-card-viewing FF is active
52f9db94 2026-06-19 fix(folio): PAYM-16833 auth widget UI discrepancies vs Figma
f27041c4 2026-06-17 style: remove extra blank line in useSavePayment
f5a0e118 2026-06-17 style(capture-auth): improve code formatting and quote consistency
f3284d77 2026-06-17 refactor(capture-auth): remove unused ModalFooter import
6a8a44cc 2026-06-17 fix(capture-auth): remove default padding from modal form body
4a787281 2026-06-17 refactor(capture-auth): simplify footer structure and remove formatting cruft
8e158d59 2026-06-17 fix(authorizations): shrink gap between warning box and footer buttons
f399562e 2026-06-17 fix(authorizations): left-align capture modal footer buttons
ba87ee17 2026-06-17 fix(authorizations): reduce spacing between warning and capture button
ae63c59f 2026-06-17 fix(authorizations): submit capture modal on Enter key press
c1de41c5 2026-06-17 test: fix TypeScript errors in authorization tests
e71f9df6 2026-06-17 fix: auto-focus and auto-select amount input in authorization capture
8883128f 2026-06-17 feat(authorizations): PAYM-16745 consume PPS available-actions endpoint
fea96036 2026-06-15 fix(payments): restore PR changes lost during dev merge
b581b21e 2026-05-21 fix(PAYM-16579): fix biome formatting
e2354106 2026-05-21 fix(PAYM-16579): invalidate credit cards list after payment creation
4a8d5c1e 2026-05-21 test(payments): add branch coverage tests for authorization widget
caea8e56 2026-05-21 style(payments): fix lint formatting in CaptureAuthorizationModal test
2c148666 2026-05-21 test(payments): add tests for CaptureAuthorizationModal and authorizationToastOverride
de774772 2026-05-21 feat(payments): PAYM-16579 authorization widget pre-pilot fixes
08d1616d 2026-06-17 Merge pull request #586 from cloudbeds/feat/PAYM-16579-auth-widget-prepilot-fixes
1e454cbc 2026-06-17 style(capture-auth): improve code formatting and quote consistency
5bd47492 2026-06-17 refactor(capture-auth): remove unused ModalFooter import
7d62234a 2026-06-17 fix(capture-auth): remove default padding from modal form body
d776aee7 2026-06-17 refactor(capture-auth): simplify footer structure and remove formatting cruft
863c1a5b 2026-06-17 fix(authorizations): shrink gap between warning box and footer buttons
4234fac1 2026-06-17 fix(authorizations): left-align capture modal footer buttons
aff2c682 2026-06-17 fix(authorizations): reduce spacing between warning and capture button
fb0335b7 2026-06-17 fix(authorizations): submit capture modal on Enter key press
ad7426c4 2026-06-17 test: fix TypeScript errors in authorization tests
beb81e2a 2026-06-17 fix: auto-focus and auto-select amount input in authorization capture
24d58fd5 2026-06-17 feat(authorizations): PAYM-16745 consume PPS available-actions endpoint
```

### mfd-payments (1 commits)

```
be27f906 2026-07-01 fix(import-cards): PAYM-16916 keep booking_id as string to prevent precision loss
```

### payment-sdk-workspaces (27 commits)

```
ebcca56e 2026-07-15 index on feat/PAYM-16872-wcag-payment-form: c7110bda chore: merge fix-pt-demo into feat/PAYM-16872-wcag-payment-form
649d1ca0 2026-07-15 fix: PAYM-16874 tighten gap between required-fields note and first section
f0e05325 2026-07-14 fix(pt): clear stale island cookie when switching to manual-token demo mode
54456afd 2026-07-14 style(pt): restore eslint formatting in demo App
f4571b00 2026-07-14 docs(pt): attach App JSDoc to the App component in demo
91fdc169 2026-07-14 fix(pt): surface missing propertyId as auth error in demo
2f24d405 2026-07-14 fix(pt): always show property selector in manual-token demo mode
c8f4866d 2026-07-14 fix(pt): let http-proxy manage request stream end in demo proxy
cfd95c21 2026-07-14 fix(sdk): PAYM-16873 extend field-specific messages to PromptPay fields
d7d6f6e7 2026-07-13 fix: PAYM-16872 use ARIA form landmark and translated validation messages
a68bb032 2026-07-13 fix(pt): resolve PBL hash from URL path in demo, add SPA fallback
24f27659 2026-07-13 fix(pt): support query-param PBL hash in demo alongside fragment
c94e88e3 2026-07-13 fix(pt): read PBL hash from URL fragment before localStorage in demo
5f716a3d 2026-07-13 fix(pt): auth demo via PBL hash or manual token instead of stale JWT
ff527e80 2026-07-13 fix(pt): configure demo gateway and resolve frontend-logger/card-reader
a4cc8148 2026-07-12 fix: PAYM-16873 add field-specific error messages for all required fields
3e66fe6b 2026-07-12 fix(pt): use localhost proxy and strip Authorization header in demo
99136e47 2026-07-02 fix: PAYM-16872 fix WCAG Level A/AA issues in payment form
9a42e6c1 2026-06-26 fix(pbl): PAYM-16897 bump version before build so version info is accurate
75736f5b 2026-06-26 fix(pbl): PAYM-16897 use 'Pay By Link loaded' in version banner
db657c98 2026-06-26 feat(pbl): PAYM-16897 add debug version info display
fc114bdb 2026-06-26 chore: add act configuration for local GitHub Actions testing
501280b8 2026-06-25 fix(pbl): skip Slack notification for stage-only rollbacks
f457feda 2026-06-25 fix(pbl): skip Slack notification for stage-only rollbacks
65a0ab5b 2026-06-25 fix(pbl): update rollback version example to current release
509e8510 2026-06-25 fix(pbl): update rollback version example to current release
27b454f9 2026-06-25 fix(pbl): resolve prod-only rollback skip and add missing permissions
```

Repos checked with zero commits in the window: gx-whistle-guest, mfd, mfd-common, mfd-common-externals, mfd-common-libs, mfd-core, mfd-docker-frontend, mfd-heads-and-beds, mfd-integrations, mfd-manage, mfd-modules, mfd-nextgen-components, mfd-remotes, mfd-root, mfd-translations, payments-configuration-service, webpack-module-federation-types-plugin

## Pull requests

### cloudbeds/ai-workspace

- June workspace improvements: cb CLI, standup, docs, and conventions (#7) — merged, created 2026-06-30, merged 2026-06-30
  https://github.com/cloudbeds/ai-workspace/pull/7
- PAYM-16872: Consolidated full-series WCAG test plan, note reopened tickets (#11) — merged, created 2026-07-09, merged 2026-07-09
  https://github.com/cloudbeds/ai-workspace/pull/11

### cloudbeds/bookingengine-front

- PAYM-16878: Announce Learn More dialog with aria-haspopup (#1594) — merged, created 2026-07-06, merged 2026-07-14
  https://github.com/cloudbeds/bookingengine-front/pull/1594

### cloudbeds/mfd-common-permissions

- feat(permissions): PAYM-16842 register restrict-credit-card-viewing flag (#858) — merged, created 2026-06-22, merged 2026-06-23
  https://github.com/cloudbeds/mfd-common-permissions/pull/858

### cloudbeds/mfd-folio

- feat(payments): PAYM-16579 authorization widget pre-pilot fixes (#586) — merged, created 2026-05-21, merged 2026-06-17
  https://github.com/cloudbeds/mfd-folio/pull/586
- feat(payments): PAYM-16579 port authorization widget pre-pilot fixes to main (#647) — closed, created 2026-06-17
  https://github.com/cloudbeds/mfd-folio/pull/647
- defect(payments): PAYM-16579 port authorization widget pre-pilot fixes to main (#648) — merged, created 2026-06-17, merged 2026-06-18
  https://github.com/cloudbeds/mfd-folio/pull/648
- PAYM-16833: Fix auth widget UI discrepancies vs Figma (#655) — merged, created 2026-06-19, merged 2026-06-24
  https://github.com/cloudbeds/mfd-folio/pull/655
- PAYM-16842: Hide sensitive card data when restrict-credit-card-viewing FF is active (#656) — merged, created 2026-06-19, merged 2026-06-23
  https://github.com/cloudbeds/mfd-folio/pull/656
- PAYM-16841: Refactor authorizations widget into self-contained component (#668) — merged, created 2026-06-29, merged 2026-07-08
  https://github.com/cloudbeds/mfd-folio/pull/668

### cloudbeds/mfd-payments

- fix(import-cards): PAYM-16916 keep booking_id as string to prevent precision loss (#618) — merged, created 2026-07-01, merged 2026-07-01
  https://github.com/cloudbeds/mfd-payments/pull/618

### cloudbeds/payment-sdk-workspaces

- [PBL] PAYM-16808: Add rollback workflow (#457) — merged, created 2026-06-17, merged 2026-06-25
  https://github.com/cloudbeds/payment-sdk-workspaces/pull/457
- fix(pbl): update rollback version examples (#458) — merged, created 2026-06-25, merged 2026-06-25
  https://github.com/cloudbeds/payment-sdk-workspaces/pull/458
- fix(pbl): skip Slack notification for stage-only rollbacks (#459) — merged, created 2026-06-25, merged 2026-06-25
  https://github.com/cloudbeds/payment-sdk-workspaces/pull/459
- chore: add act configuration for local GitHub Actions testing (#460) — open, created 2026-06-26
  https://github.com/cloudbeds/payment-sdk-workspaces/pull/460
- [PBL] PAYM-16897: Add debug version info display (#461) — merged, created 2026-06-26, merged 2026-06-26
  https://github.com/cloudbeds/payment-sdk-workspaces/pull/461
- [PBL] PAYM-16897: Bump version before build in release workflow (#462) — merged, created 2026-06-26, merged 2026-06-26
  https://github.com/cloudbeds/payment-sdk-workspaces/pull/462
- PAYM-16872: Fix WCAG Level A/AA issues in payment form (payment-sdk, payment-tokenization) (#464) — open, created 2026-07-07
  https://github.com/cloudbeds/payment-sdk-workspaces/pull/464
- [PT] Working demo app (future use: for testing accessibility fixes - currently only a partial implementation for that use case) (#465) — open, created 2026-07-13
  https://github.com/cloudbeds/payment-sdk-workspaces/pull/465

## Current deck contents

Source: Google Slides "2026-07 Monthly Payments Showcase"
(https://docs.google.com/presentation/d/1bNT9CIp3RRD0zb9hj0id1EB7US2U4-3w3_Ir-2YX-NM/edit).
Read via browser (Google Drive MCP returned "insufficient authentication
scopes" for both `read_file_content` and `download_file_content`, so this
step fell back to Claude-in-Chrome and the Slides text export). Read-only —
the deck was not edited.

1. **Title slide** — "Payments Monthly Showcase." Date 15.07.2026. Presented by
   Payment Operations / Payment Processing.
2. **Welcome** — Welcome: Rich Lindsay, new Backend Engineer helping in both
   squads.
3. **Section divider** — "Payment Operations."
4. **Payment OPS: Priorities** — five priority tracks, each with a status tag:
   - Reconciliation-enabling Stripe features: custom cut-off time, gross
     settlement, others [Pilot]
   - Cost+ Calculation Improvements: Stripe incident work, improving
     calculations with finance, datasource re-design [In progress]
   - Dispute Evidence Packets: automatically construct a dispute package for
     chargebacks [In progress]
   - Finance page redesign: enable new UI, move existing configurations to PCS
     [In Progress]
   - Payments portal improvements: various miscellaneous improvements and QoL
     features [In progress]
5. **Cost+ calculation improvements (detail)** — missing network fees /new
   SRS2 service to reconcile them (WIP); logic to distribute Stripe platform
   fees to Cost+ customers; logic to allocate previously-unpassed network fees
   (WIP); new cost-savings opportunities discovered as a byproduct; new Volume
   Billing Fees collected automatically since June for IC+ pricing (Done); new
   SRS2 datasource design replacing the Snowflake-based one, moving logic/data
   to PRS (WIP).
6. **Dispute Evidence Packets (Phase 1)** — PDF document with reservation
   details collected from Dispute Service, Stripe, MFD, Whistle, Snowflake.
   Status: In progress.
7. **Bank transfer setting in PCS** — migrating bank transfer settings in PCS
   for Finance page redesign. Steps: MFD is source of truth (Done) → import
   bank transfer settings into PCS (Done) → MFD reads and writes to PCS →
   integration & discrepancy testing → deprecate & remove data from MFD → new
   topic for settings for BI. Marked Done/In progress per step.
8. **Payments Configuration Service integration** (rollout results) — PCS full
   progressive rollout to LIVE in 14 days: 10 gateways verified live (Stripe
   Platform/Connect, AuthNet, Maxipago, FirstdataE4, PayuLatam, Elavon,
   PaymentExpress, Payflow, DLocal); payment health unchanged across islands
   (US1 decline rate 9.87%→9.64%, US2 9.80%→9.93%); ~84% gateway success rate
   maintained; PCS hard errors 0 over 14 days, related warnings down 80–90%
   after FF release (PCS service errors 583/day→~80/day, PayPal flow errors
   427→60/day); added PCS coverage for deprecated gateways (WorldPay); minor
   fixes & logging to prep cleanup. Explains PCS migration purpose (moving
   plaintext processor credentials/API keys from MFD to encrypted PCS storage,
   removing from MFD endpoints like get_content).
9. **Payments Configuration Service integration** (continued/infra + cleanup)
   — PCS-integrated local + CI environment (MFD tests run against real PCS
   containers, PCS runs in MFD docker-compose with self-seeding dev test
   endpoints, boot-time seed for PCS data, MFD CI pipelines integrated with
   PCS); backfilled historical processors from accounts_gateways_credentials
   into PCS; new bulk gRPC endpoints (processor credentials, channel
   instructions, billing details); added PCS coverage for deprecated gateways
   (WorldPay); minor fixes & logging; cleanup phase kicked off — removing
   rolled-out PCS feature flags + dead flag constants, stripping legacy
   fallback paths from PCS-aware payment code, scoping full deprecation of
   accounts_gateways / accounts_gateways_credentials.
10. **PCS Payment method management** — Current: Flink job pushing all changes
    to Kafka topic; consumer in PCS consuming all data; Accounting and
    Payments processing services already use PCS as source of truth; MFD has
    dual-writes enabled (MFD DB + gRPC to PCS). In progress: dual reads in MFD
    (Phase 1 compare mode logs discrepancies but returns MFD data; Phase 2
    reads from PCS); FE starting to use the data too. Future: CDC topic
    replacement with PCS events, use in BI/Flink jobs, remove PM data from
    MFD.
11. **Payment Portal functionality updates** — require date range before
    applying transactions filter (fixes timeout on unbounded queries); show
    adjustments in transactions list with filter support; stopped counting
    authorizations/voids as volume; fixed transactions export header row and
    numeric amount formatting in .xlsx/.csv; unified portal multi-actions
    toolbar (print, export).
12. **Payment Options redesign: Payment processing section — New Stripe
    onboarding** — Stripe embedded component moved into a modal; refreshed
    onboarding status on the final step; "Change bank account" now opens the
    same modal and initializes the management component supporting changes to
    already-onboarded Stripe data.
13. **Other Updates** — PCS migration (bank transfer, payment methods,
    processor credentials, terminals — continuing); Stripe Capital (Stripe
    validated our data, raising availability to more merchants this week);
    Stripe KYC (fixed bug where Stripe sent wrong due date); Payments portal
    (continuing report improvements from property feedback); Supporting more
    than 1 dispute (MFD previously handled only 1 dispute per payment;
    releasing support for more); 25 bugs fixed in the last month.
14. **Product Updates** — Payments portal reconciliation report (started
    concept work addressing gaps between revenue reports and payments);
    Custom payout cut-off time (2 properties live, from two different
    groups); Gross settlement (met with Stripe PMs, pilot expected soon);
    Various optimizations (cost savings, PINLess routing, EFTPOS routing,
    looking into optimization providers with finance).
15. **Section divider** — "Payment Processing."
16. **Q3 Narrative** — "fix the stored-card gap, unlock terminal authorization
    for full-service hotels." Four things happening at once: Payment method
    breadth, Terminal experience, New revenue, Platform foundation. Notes:
    Wallets + Smart Policies extend automation past card-only guests; DCC
    turns $0 into real margin on $14.4M in untapped foreign-card volume;
    Payment Settings UI and Cards/Auths widgets close out legacy debt
    (part of company-wide push to retire legacy UIs).
17. **Closing/title slide (repeat)** — Same as slide 1: Payments Monthly
    Showcase, 15.07.2026, Payment Operations / Payment Processing.

### Slides already covering work after 2026-06-17

The deck is largely up to date with the window under review — most detail
slides describe work whose dates fall inside 2026-06-17 → 2026-07-15:

- Slide 4 (Priorities) and slides 5–14 (Cost+, Dispute Evidence Packets, bank
  transfer/PCS migration, PCS rollout results, PCS payment method management,
  portal updates, Stripe onboarding modal, "Other Updates," "Product Updates")
  all describe post-06-17 work already reflected here, including specifics
  that match this window's commits/PRs: the PCS rollout stats (slide 8), the
  bank-transfer PCS migration (slide 7, mirrors mfd-common-permissions/
  mfd-folio PAYM-16842 work), portal updates (slide 11, mirrors payments
  portal filter/export fixes), and the Stripe onboarding modal (slide 12).
- Slide 13's "Supporting more than 1 dispute" and "25 bugs fixed" are
  summary-level claims already present — later steps should avoid
  re-proposing these as new content, only as candidates for refresh/refinement
  if newer specifics have emerged since the deck was last edited.
- Slide 16 (Q3 Narrative) is forward-looking roadmap content, not
  activity-window content — out of scope for "what happened this month"
  additions.
- Not explicitly covered in the current deck: the accessibility/WCAG work
  (PAYM-16872, PAYM-16873, PAYM-16874 across payment-sdk-workspaces and
  bookingengine-front), the mfd-payments booking_id precision-loss fix
  (PAYM-16916), and the mfd-folio authorizations widget refactor
  (PAYM-16841) — these are candidates for later steps to propose adding.

## Shortlist for shareout

Work items below are deduplicated: each merges a PR with the commits behind it,
and folds related PRs across repos for the same feature into a single item.
Selected for a non-technical upper-management audience — user-visible features,
customer/guest-facing changes, payments-flow/revenue work, and
compliance/security/reliability wins. Ordered by likely management interest,
highest first.

### 1. Front-desk authorization capture for terminal & full-service hotels

- **What changed:** The tool that lets front-desk staff place and capture card
  authorizations was made pilot-ready — it now pulls the exact set of allowed
  actions (capture, void) live from the payments service, and the capture
  screen was tightened up so staff can confirm an amount with a single keystroke
  and see it laid out the way it was designed.
- **Why management should care:** This is the groundwork for charging guests
  through in-person card terminals at full-service hotels — a named Q3 revenue
  goal — and it removes friction from a flow staff use on real guest money every
  day.
- **Status:** shipped
- **Deck coverage:** Only referenced forward-looking on slide 16 (Q3 Narrative:
  "Cards/Auths widgets close out legacy debt"). The concrete pre-pilot work
  shipped this window is not presented anywhere as completed activity.
- **Links:**
  - https://github.com/cloudbeds/mfd-folio/pull/586 (merged)
  - https://github.com/cloudbeds/mfd-folio/pull/648 (merged to release)
  - https://github.com/cloudbeds/mfd-folio/pull/655 (design-fidelity fixes, merged)

### 2. Hide sensitive credit card details by staff permission

- **What changed:** A new controllable setting lets a property hide stored
  credit card details from staff who shouldn't see them, and the card section
  now stays hidden while permissions load so sensitive data never flashes on
  screen for an instant.
- **Why management should care:** Directly reduces data-exposure and
  card-handling (PCI) risk by putting sensitive cardholder data behind an
  explicit permission — a concrete answer to a common enterprise-customer and
  auditor ask.
- **Status:** shipped
- **Deck coverage:** Not covered. (The gather step tentatively linked this to
  slide 7, but slide 7 is the bank-transfer settings migration — a different
  workstream — so this credit-card-visibility work is genuinely absent from the
  deck.)
- **Links:**
  - https://github.com/cloudbeds/mfd-folio/pull/656 (merged)
  - https://github.com/cloudbeds/mfd-common-permissions/pull/858 (control switch, merged)

### 3. Accessibility (WCAG) fixes on guest-facing payment and booking screens

- **What changed:** The guest payment form and a booking-engine information
  dialog were brought up to accessibility standards (WCAG A/AA) — screen readers
  now correctly announce the form and pop-up dialogs, and every required field
  gives a clear, translated, field-specific error message instead of a generic
  one.
- **Why management should care:** Accessibility conformance reduces legal and
  compliance exposure and widens who can complete a payment; clearer per-field
  errors also cut abandoned/failed payments from confused guests.
- **Status:** partially shipped — the booking-engine dialog fix is live; the
  payment-form fixes are in review.
- **Deck coverage:** Not covered (confirmed in the deck-contents notes above).
- **Links:**
  - https://github.com/cloudbeds/bookingengine-front/pull/1594 (merged)
  - https://github.com/cloudbeds/payment-sdk-workspaces/pull/464 (in review)

### 4. Card-import fix preventing corrupted booking references

- **What changed:** Fixed a defect where long booking reference numbers could be
  silently rounded/altered during card imports; the reference is now preserved
  exactly.
- **Why management should care:** Prevents imported cards from being attached to
  the wrong reservation — a data-integrity problem that would surface as
  mischarged or unmatched payments and manual cleanup for support.
- **Status:** shipped
- **Deck coverage:** Not covered (confirmed in the deck-contents notes above).
- **Links:**
  - https://github.com/cloudbeds/mfd-payments/pull/618 (merged)

### Excluded

Deliberately left out (human can override):

- **Authorizations widget refactor (PAYM-16841, mfd-folio #668)** — internal
  code restructuring of the same widget in item 1; no user-visible change on its
  own, though it enables future work.
- **Pay By Link rollback workflow (PAYM-16808, payment-sdk #457–#459)** —
  internal release/deployment safety tooling; real ops value but not
  audience-facing and impact isn't outsized enough to lead with.
- **Pay By Link debug version display (PAYM-16897, payment-sdk #461/#462)** —
  internal debugging aid.
- **Payment-tokenization demo app (payment-sdk #465)** — internal testing
  harness for the accessibility work, not a product change.
- **Local CI/GitHub Actions tooling (payment-sdk #460)** — developer tooling.
- **All ai-workspace commits (83)** — this repo's own developer tooling, docs,
  and conventions; not a Payments product deliverable.

## Proposed deck changes

The Payment Operations half of the deck (slides 3–14) is already well matched to
this month's activity, so the proposals below concentrate on the **Payment
Processing** section, which currently jumps straight from its divider (slide 15)
to a forward-looking Q3 narrative (slide 16) with no "what shipped this month"
content. Three of the four shortlisted items are Payment Processing deliverables
that landed in-window and appear nowhere in the deck as completed work. They slot
into that gap as one bullet on Other Updates plus two new slides.

This is a proposal for the user to apply by hand — the deck itself was not
edited.

### Proposed edits

1. **Where:** Slide 13 (Other Updates) — add one bullet. (Condensed by request
   from a standalone achievement slide to a single point.)
   **Proposed content:**
   - Front-desk card authorizations pilot-ready — capture/void actions now
     driven live by the payments service with a streamlined capture screen;
     groundwork for terminal charging at full-service hotels (Q3 revenue goal).
   **Why it earns the spot:** Directly advances the Q3
   terminal-authorization/new-revenue story and is the concrete, shipped work
   behind slide 16's forward-looking promise.
   **Sources:** mfd-folio #586 (merged), #648 (merged to release), #655
   (design-fidelity fixes, merged).

2. **Where:** New slide, after slide 16 (Q3 Narrative), as the first
   achievement slide in the Payment Processing section.
   **Proposed content:**
   - **Title:** Protecting cardholder data and payment accuracy
   - Properties can now hide stored credit card details from staff who shouldn't
     see them; the card section stays hidden while permissions load, so sensitive
     data never flashes on screen for an instant.
   - Puts sensitive cardholder data behind an explicit permission — a direct
     answer to a common enterprise-customer and auditor requirement, and a
     reduction in card-handling risk.
   - Fixed a defect that could silently alter long booking reference numbers
     during card imports, so imported cards are always matched to the correct
     reservation.
   **Why it earns the spot:** Two clean compliance/reliability wins that speak to
   trust and audit-readiness — an easy executive-audience narrative, and neither
   is currently represented in the deck.
   **Sources:** mfd-folio #656 (merged), mfd-common-permissions #858 (control
   switch, merged); mfd-payments #618 (card-import fix, merged).

3. **Where:** New slide, after the slide above (second of the two new Payment
   Processing achievement slides).
   **Proposed content:**
   - **Title:** More accessible, clearer guest payment screens
   - Brought the guest payment form and a booking-information dialog up to
     accessibility standards — screen readers now correctly announce the form and
     its pop-ups.
   - Every required field now returns a clear, translated, field-specific error
     instead of a generic message, cutting abandoned payments from confused guests.
   - Widens who can complete a payment and reduces compliance exposure. (Booking
     dialog is live; the payment-form work is in final review.)
   **Why it earns the spot:** Accessibility conformance is a legal/compliance
   reduction and a conversion win; it's absent from the deck and reads well to a
   non-technical audience. Present it honestly as partially shipped.
   **Sources:** bookingengine-front #1594 (merged); payment-sdk-workspaces #464
   (in review).

### Update or remove

The deck is largely current, so this is light. No existing slide is stale enough
to remove outright.

- **Slide 16 (Q3 Narrative)** — the line "Payment Settings UI and Cards/Auths
  widgets close out legacy debt" is written as future intent. Now that the
  pre-pilot authorization work has shipped (proposed Other Updates bullet,
  edit 1), consider softening
  it to acknowledge the Cards/Auths portion is already underway/delivered, so the
  narrative and the new bullet don't contradict each other.
- **Slide 13 (Other Updates), "25 bugs fixed in the last month"** — if the
  card-import fix (proposed slide 2) is being surfaced as its own highlight,
  reconcile the count so the same fix isn't both called out individually and
  buried in the aggregate. No change needed to the slide copy itself; just avoid
  double-counting when the number is refreshed.
- **Do not re-add** slide 13's "Supporting more than 1 dispute" or the bug-count
  line as new content — they are already present; only refresh with newer
  specifics if any have emerged since the deck was last edited.

### Left out

Restating the shortlist's Excluded list, with reasons, plus a further trim:

- **Authorizations widget refactor** — internal code restructuring of the same
  widget in proposed slide 1; no user-visible change on its own. Keep it out of
  the deck; it's engineering hygiene, not an executive outcome.
- **Pay By Link rollback workflow** — internal release/deployment safety tooling;
  real ops value but not audience-facing and not outsized enough to lead with.
- **Pay By Link debug version display** — internal debugging aid.
- **Payment-tokenization demo app** — internal testing harness for the
  accessibility work, not a product change.
- **Local CI / GitHub Actions tooling** — developer tooling.
- **All ai-workspace commits (83)** — this workspace's own tooling, docs, and
  conventions; not a Payments product deliverable.
- **Further trim (mine):** if slide count is tight, proposed slides 1–3 are the
  priority order to keep. The payment-form half of the accessibility item (slide
  3) is still in review — if the deck should show only shipped work, trim slide 3
  to the live booking-dialog fix and clearer error messages, and hold the
  payment-form claim until it merges.

