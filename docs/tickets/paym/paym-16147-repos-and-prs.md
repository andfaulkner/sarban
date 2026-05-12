# PAYM-16147 — Repos & PRs

## Repos with Changes

| Repo | Branch | Has PR |
|------|--------|--------|
| mfd-common | feat/PAYM-16147-vcc-manual-import | Yes |
| mfd-common-permissions | feat/PAYM-16147-add-ff-vcc-manual-import | Yes |
| mfd-heads-and-beds | feat/PAYM-16147-vcc-manual-import | Yes |
| mfd-payments | feat/PAYM-16147-vcc-manual-import | Yes |
| mfd | feat/PAYM-16147-vcc-manual-import | Yes (closed) |
| payment-sdk-workspaces | feat/PAYM-16147-card-token-form-horizontal-layout | Yes |

## Pull Requests

### Open PRs

| Repo | PR | Title | Link |
|------|-----|-------|------|
| mfd-common | #2889 | feat(PAYM-16147): add queryHash option to useQueryPropertyPaymentConfiguration | https://github.com/cloudbeds/mfd-common/pull/2889 |
| mfd-common-permissions | #708 | feat: add FF feature.payment-processing.vcc-manual-import | https://github.com/cloudbeds/mfd-common-permissions/pull/708 |
| mfd-heads-and-beds | #768 | feat(PAYM-16147): add VCC import icon to reservations page action bar | https://github.com/cloudbeds/mfd-heads-and-beds/pull/768 |
| mfd-payments | #563 | feat(PAYM-16147): VCC manual import as row-based grid (Tokenex-only) | https://github.com/cloudbeds/mfd-payments/pull/563 |
| payment-sdk-workspaces | #433 | feat(pt): add horizontal layout opt-in to CardTokenForm / PaymentCardForm | https://github.com/cloudbeds/payment-sdk-workspaces/pull/433 |

### Closed PRs

| Repo | PR | Title | Link |
|------|-----|-------|------|
| mfd | #7628 | feat(payments): PAYM-16147 add VCC manual import endpoint | https://github.com/cloudbeds/mfd/pull/7628 |
| mfd | #7649 | feat(payments): PAYM-16147 extend /hotel/save_credit_card with force_vcc for VCC manual import | https://github.com/cloudbeds/mfd/pull/7649 |

## Current PR Status (2026-05-06)

| Repo | PR | State | CI | Review | Merge Status |
|------|-----|-------|-----|--------|--------------|
| mfd-common-permissions | #708 | **MERGED** | pass | Approved (rbilash) | Done |
| mfd-common | #2889 | **MERGED** | pass | Approved (rbilash) | Done |
| mfd-heads-and-beds | #768 | **MERGED** | pass | Approved (AlonaWork, rbilash) | Done |
| mfd-payments | #563 | OPEN | pass | **No approvals yet** | Blocked on review |
| payment-sdk-workspaces | #433 | OPEN | pass | **No approvals yet** | Blocked on review |
| mfd (backend) | #7697 (PAYM-16384) | **MERGED** | — | — | Merged Apr 28 to main |
| mfd-common | #2941 | OPEN | pending | **No approvals yet** | Dep bump: payment-tokenization 3.5.1→3.6.2 |

## CI Fix Status

| Repo | PR | CI Status | Fix Applied |
|------|-----|-----------|-------------|
| payment-sdk-workspaces | #433 | All checks passing | No fix needed |
| mfd-common-permissions | #708 | All checks passing | Empty commit to retrigger (runner timeout) |
| mfd-common | #2889 | All checks passing | Cast `PaymentVccManualImport` flag in `AppRoutes.tsx` to bypass TS error until mfd-common-permissions publishes the flag |
| mfd-payments | #563 | All checks passing | (1) Applied biome formatting to vcc-import files + excluded remote type stubs; (2) Added `--forceExit` to `test:coverage:ci` to prevent jest hanging |
| mfd-heads-and-beds | #768 | All checks passing | Added `--forceExit` to `test:coverage:ci` to prevent jest hanging (same issue as mfd-payments) |

---

## TODO — What's Left to Complete PAYM-16147

### Immediate (blocking merge)

- [ ] **Get review approval on mfd-payments #563** — the main VCC import page. No reviewers have approved yet. Request review from a teammate.
- [ ] **Get review approval on payment-sdk-workspaces #433** — adds `horizontal` prop to CardTokenForm. Also no approvals yet.

### After reviews pass

- [ ] **Merge payment-sdk-workspaces #433** → triggers publish of `@cloudbeds/payment-tokenization` with the `horizontal` prop
- [ ] **Merge mfd-payments #563** → the actual VCC import grid page lands on `dev`

### Post-merge follow-up

- [x] **Follow-up PR: bump payment-tokenization dep in mfd-common** — [#2941](https://github.com/cloudbeds/mfd-common/pull/2941) bumps `@cloudbeds/payment-tokenization` from `3.5.1` to `3.6.2`. mfd-payments already at `3.6.2` and already passes `horizontal={true}`. The remaining `sx` overrides (hide submit button, hide section headings, remove margins, field flex sizing) are legitimately needed — `horizontal` only handles layout direction.

### Testing & Rollout (Phase R6 + R8)

- [ ] **E2E manual test on property 177070** — run the full test plan in `paym-16147-manual-test-plan.md`. Requires all MFE containers on feature branches (now merged to dev, so dev branch will work). Backend `force_vcc` is already on `main` via PAYM-16384.
- [ ] **Enable feature flag on dev-ga** — `feature.payment-processing.vcc-manual-import` in LaunchDarkly
- [ ] **Verify on dev-ga** — icon visible on reservations page, page loads, card import flow works end-to-end
- [ ] **Stage-ga verification** — after next release cycle promotes to stage, enable flag and re-test
- [ ] **Disable flag post-onboarding** — feature is intentionally temporary; turn off after the property's bulk import is complete

### Already Done

- [x] Backend endpoint (`force_vcc` on `/hotel/save_credit_card`) — PAYM-16384, merged to main
- [x] Feature flag registration (mfd-common-permissions #708) — merged
- [x] Route + queryHash for per-row cred fetch (mfd-common #2889) — merged
- [x] Reservations page icon (mfd-heads-and-beds #768) — merged
- [x] All 23 translation keys dispatched via Crowdin
- [x] All CI checks green across all 5 open PRs
- [x] `@cloudbeds/payment-tokenization@3.6.0-vcc.1` published and installed in mfd-common + mfd-payments
