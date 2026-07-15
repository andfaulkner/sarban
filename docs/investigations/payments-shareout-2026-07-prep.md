# Payments Monthly Shareout Prep — activity since 2026-06-17

**Data window:** 2026-06-17 → 2026-07-15

**Author under review:** Andrew Faulkner (andrew.faulkner@cloudbeds.com)

**Status:** Step 1 of shareout prep chain — collecting commit activity. Later steps will append sections analyzing features, fixes, and other contributions.

## Commits by repo

### ai-workspace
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

### bookingengine-front
383e4fd2 2026-07-14 test(PAYM-16878): assert aria-haspopup=dialog renders on the learn-more button
e33836ac 2026-07-12 index on main: 0bb324eb Merge pull request #1600 from cloudbeds/fix/BENG-4125-immersive-popup-apply-button
5741f525 2026-07-06 fix(payment): PAYM-16878 announce Learn More dialog with aria-haspopup

### mfd-common-permissions
b573257 2026-06-22 feat(permissions): PAYM-16842 register restrict-credit-card-viewing flag

### mfd-folio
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

### mfd-payments
be27f906 2026-07-01 fix(import-cards): PAYM-16916 keep booking_id as string to prevent precision loss

### payment-sdk-workspaces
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

**Repos checked with zero commits:** 
gx-whistle-guest, mfd, mfd-common, mfd-common-externals, mfd-common-libs, mfd-core, mfd-docker-frontend, mfd-heads-and-beds, mfd-integrations, mfd-manage, mfd-modules, mfd-nextgen-components, mfd-remotes, mfd-root, mfd-translations, payments-configuration-service, webpack-module-federation-types-plugin
