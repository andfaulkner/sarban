# Auth Drawer — Implementation & Test Plan

## Scope

This document covers remaining work and end-to-end testing for the authorization widget across two overlapping epics:

| Epic | Focus | Deadline |
|------|-------|----------|
| PAYM-15999 | Authorization widget in reservation drawer | June 23, 2026 |
| PAYM-16740 | Terminal auths for Vacatia pilot | June 30, 2026 |

## Ticket Status Summary

### PAYM-15999 Children (Andrew's)

| Ticket | Summary | Status | PR |
|--------|---------|--------|----|
| PAYM-16121 | Authorizations List View | Done | [mfd-folio#557](https://github.com/cloudbeds/mfd-folio/pull/557) (merged) |
| PAYM-16122 | Authorization Actions: Capture & Void | Done | [mfd-folio#557](https://github.com/cloudbeds/mfd-folio/pull/557) (merged) |
| PAYM-16312 | Loading indicator for Capture/Void | Done | [mfd-folio#557](https://github.com/cloudbeds/mfd-folio/pull/557) (merged) |
| PAYM-16579 | Auth Widget Pre-Pilot Fixes | In Review | [mfd-folio#586](https://github.com/cloudbeds/mfd-folio/pull/586) (approved, CI green) |
| PAYM-16745 | [FE] Update Auth Widget for PPS endpoint | In Progress | Not yet opened |

### PAYM-16740 Children (Mixed)

| Ticket | Summary | Status | Owner |
|--------|---------|--------|-------|
| PAYM-16742 | [FE] Charge/Authorize radio buttons for Terminal | In Review | Ruslan |
| PAYM-16743 | [BE] Update /connect/payment/add for terminal | In Progress | Vova |
| PAYM-16744 | [BE] PPS available-actions endpoint | In Refinement | Vova |
| PAYM-16632 | Implement Capture as available action in PPS | In Progress | Vova |
| PAYM-16745 | [FE] Update Auth Widget for PPS endpoint | In Progress | Andrew |

### Dependencies

- Vova deployed the PPS available-actions REST endpoint to **stage-us2** on June 16
- Capture support expected "in a few hours" from June 17 (PAYM-16632) — verify on stage-us2
- Terminal auth backend (PAYM-16743) — `mfd PR #8522` in progress
- **Per call with Vova:** Frontend can be coded against mock data and released behind flag before capture is live. Capture button auto-appears when backend adds it (server-driven visibility). Execution goes through existing `POST /connect/payment/add` endpoint — PPS only determines which buttons to show.

---

## Remaining Implementation

### Phase 1: Stack on Existing Branch

PAYM-16745 work goes on top of the existing `feat/PAYM-16579-auth-widget-prepilot-fixes` branch (PR #586, already approved + CI green). All commits stack in the same PR.

### Phase 2: PAYM-16745 — Available-Actions Integration

#### 2a. Types (`src/models/authorizations/Authorization.ts`)

```typescript
interface AvailableAction {
  action: string; // 'void' | 'capture' | 'refund'
  parameters: Record<string, string>;
}

interface PaymentActionsResponseItem {
  id: number;
  operation: { id: number; type: string };
  actions: AvailableAction[];
}

interface PaymentActionsResponse {
  data: PaymentActionsResponseItem[];
}
```

#### 2b. New hook (`src/models/authorizations/useQueryAvailableActions.ts`)

- React Query hook calling `GET /payments-processing/v1/payments/actions?filters=id:in:<csv_ids>`
- Headers: `Authorization: Bearer <jwt>`, `X-PROPERTY-ID: <propertyId>`
- Collects payment IDs from authorization list, sorts by date desc, caps at 100
- Returns `Map<string, AvailableAction[]>` keyed by `operation.id` (NOT top-level `id`)
- Gated on `isEnabled(FeatureFlag.TerminalAuths)` — query disabled when flag is OFF
- Does NOT block initial widget render — runs as a secondary query

#### 2c. Update `ActionsSection.tsx`

- Extract payment IDs from the derived `authorizations` array
- Call `useQueryAvailableActions(paymentIds, propertyId)` when terminal-auths flag is ON
- Pass `availableActionsMap` and `isActionsLoading` to `AuthorizationsAccordionContent`

#### 2d. Update `AuthorizationsAccordionContent.tsx`

- Accept optional `availableActionsMap?: Map<string, AvailableAction[]>`
- When map is present AND has entry for a given `paymentId`:
  - Render action menu items from `actions[]` instead of hardcoded Capture/Void
  - For "capture" action: open `CaptureAuthorizationModal` with `parameters.capturable_amount` and `parameters.currency`
  - For "void" action: use existing void flow, pass `parameters` to mutation
  - For "refund" action: render refund option (if applicable)
  - If `actions[]` is empty: hide action dropdown
- When map is absent (flag OFF): keep existing hardcoded behavior

#### 2e. Update `CaptureAuthorizationModal.tsx`

- Accept optional `capturableAmount?: number` and `capturableCurrency?: string` from endpoint params
- When provided: use `capturableAmount` as max validation instead of `authorizedAmount` from credit card log
- When not provided: fall back to existing behavior

#### 2f. Tests

- `useQueryAvailableActions.test.ts` — mock fetch, verify map keyed by `operation.id`, verify cap at 100, verify disabled when flag OFF
- Update `AuthorizationsAccordionContent.test.tsx` — server-driven actions (flag ON), fallback (flag OFF), empty actions → hidden menu
- Update `CaptureAuthorizationModal.test.tsx` — pre-filled from `capturable_amount` param

---

## Test Plan

### Test Environments

| Environment | Property ID | Property Name | Purpose |
|-------------|-------------|---------------|---------|
| stage-us1 | 177070 | Home sweet home | PAYM-16579 pre-pilot fixes (existing test property) |
| stage-us2 | 414647 | (Vova's test property) | PAYM-16745 available-actions endpoint (deployed here) |

**Prerequisites for all tests:**
- Logged into Cloudbeds stage as a user with payment permissions
- CBP Stripe gateway enabled on the test property
- At least one saved credit card on a reservation

### A. Pre-Pilot Fixes (PAYM-16579 — PR #586)

**Feature Flag:** `NewAuthorizationDrawer` (`feature.payment-processing.new-authorization-section-in-reservation-drawer`) — must be ON

#### A.1 Toast Notifications

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| A.1.1 | Non-3DS auth toast | Saved Cards → 3-dot → Authorize → enter $10 → submit | Toast: "Successful Authorization / it will appear on the Authorizations widget shortly" |
| A.1.2 | 3DS auth no toast | Use Stripe test card `4000 0027 6000 3184` → Authorize | 3DS alert dialog appears. After dismissal, **no toast** |
| A.1.3 | Old toast gone | Any successful non-3DS authorization | Old text "Transaction submitted / It will appear in the transaction list shortly" must NOT appear |

#### A.2 Widget Display

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| A.2.1 | Total Capturable label | Create 2+ non-3DS auths ($50, $30) → expand accordion | Total row reads "Total Capturable: $80.00" |
| A.2.2 | Pending excluded from total | Create a pending 3DS auth alongside active auths | Pending amount NOT in total. E.g. $50 active + $20 pending → total $50 |
| A.2.3 | All pending total | Only pending 3DS auths exist | Header: `Authorizations (2) $0.00` — acceptable |
| A.2.4 | Collapsed header shows amount | Collapse accordion | Header shows `Authorizations (N)` + `$XX.XX` |
| A.2.5 | Expanded header hides amount | Expand accordion | `$XX.XX` disappears from header |
| A.2.6 | Pending rows grayed out | Expand with pending + active auths | Pending rows: reduced opacity (0.5), muted text (fog.400), subdued bg (fog.50) |
| A.2.7 | Pending rows no actions | Pending 3DS row → look for 3-dot menu | No action menu on pending rows (32px placeholder instead) |

#### A.3 Capture Flow

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| A.3.1 | Modal opens | Active auth → 3-dot → "Capture Authorization" | Modal opens with amount pre-filled to authorization amount |
| A.3.2 | Over-amount validation | Change amount to exceed auth amount (e.g. $150 on $100 auth) | Capture button disabled, validation error shown |
| A.3.3 | Zero amount validation | Set amount to $0 | Validation error (min $0.01) |
| A.3.4 | Partial capture | Enter $35 on $100 auth → confirm | Modal closes, success toast, auth list refreshes |
| A.3.5 | Release warning | Open capture modal (any amount) | Warning: "Any un-captured portion will be released by the processor and cannot be recovered." |

#### A.4 Visual Polish

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| A.4.1 | No stray divider | FF ON → look between Actions section and Event Summary | No extra horizontal line |
| A.4.2 | FF OFF no regression | FF OFF → same boundary area | Event Summary section unchanged |

#### A.5 Auto-Refresh

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| A.5.1 | After new auth | Add Payment → Authorize | Widget updates with new row, no page refresh needed |
| A.5.2 | After void | Void existing auth via 3-dot menu | Row disappears, total updates, no page refresh |
| A.5.3 | After capture | Capture existing auth | Auth removed/updated, total recalculates, no page refresh |

### B. Available-Actions Integration (PAYM-16745)

**Feature Flag:** `feature.payment-processing.terminal-auths` — must be ON
**Environment:** stage-us2 (where PPS endpoint is deployed)

#### B.1 Server-Driven Actions

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| B.1.1 | Actions from endpoint | Flag ON → open reservation with auths → expand widget | Action buttons match what PPS endpoint returns (void, capture, refund — only what's available) |
| B.1.2 | No capture if not available | Auth where PPS returns only "void" | Only "Void" appears in 3-dot menu — no "Capture" |
| B.1.3 | Capture with PPS params | PPS returns capture with `capturable_amount: "90.21"` | Capture modal pre-fills with $90.21, currency from `parameters.currency` |
| B.1.4 | Flag OFF unchanged | Flag OFF → same reservation | Hardcoded Capture/Void buttons (existing behavior) |
| B.1.5 | Empty actions = no menu | Auth where PPS returns `actions: []` | No 3-dot menu (hidden, similar to pending 3DS) |
| B.1.6 | String params preserved | Execute any action via PPS | Network request passes all parameter values as strings (check DevTools) |

#### B.2 Non-Blocking Fetch

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| B.2.1 | Widget renders before actions load | Open reservation with auths (flag ON) | Auth list renders immediately; action buttons may show loading state briefly, then populate from endpoint |
| B.2.2 | Slow endpoint | Simulate network delay (DevTools throttling) | Widget fully readable, totals visible; action menus populate when fetch completes |

#### B.3 ID Matching

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| B.3.1 | operation.id matching | Auth with capture child (where top-level `id` differs from `operation.id`) | Correct actions appear on the correct authorization row |

#### B.4 Void via PPS (End-to-End)

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| B.4.1 | Void stored-card auth | Flag ON → void a standard card auth | Void succeeds, auth removed from widget |
| B.4.2 | Void terminal auth | Flag ON → void a terminal auth (once PAYM-16742/16743 are done) | Void succeeds end-to-end |

#### B.5 Capture via PPS (End-to-End)

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| B.5.1 | Full capture | Flag ON → capture full authorized amount | Success, auth removed/updated |
| B.5.2 | Partial capture | Flag ON → capture $35 of $100 auth | Success, remainder released |

### C. Regression Tests

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| C.1 | Both flags OFF | Disable both `NewAuthorizationDrawer` and `terminal-auths` | No authorization section visible, no console errors |
| C.2 | Auth drawer ON, terminal OFF | Only `NewAuthorizationDrawer` ON | Original hardcoded widget behavior, no PPS call in Network tab |
| C.3 | Saved Cards unaffected | Auth drawer ON → check Saved Cards section | Cards section works normally, no layout shifts |
| C.4 | Folio tab unaffected | Auth drawer ON → check Folio tab (transactions, payments) | No regressions in transaction list, payment actions |

### D. Test Cards

| Card | Purpose |
|------|---------|
| `4242 4242 4242 4242` | Standard Visa — non-3DS authorize/capture/void |
| `4000 0027 6000 3184` | Visa 3DS required — triggers 3DS authentication flow |
| `5555 5555 5555 4444` | Mastercard — non-3DS, verifies brand icon rendering |
| `3782 822463 10005` | Amex — verifies brand icon rendering |

---

## Slack Thread Reference

The PPS available-actions API contract was discussed in [#payments_devs](https://cloudbeds.slack.com/archives/G01ED169CQY/p1781199156215659). Key decisions:

1. **GET not POST** (changed June 16)
2. **Filter syntax:** `filters=id:in:<csv_ids>` per [REST API Modeling Specification](https://cloudbeds.atlassian.net/wiki/spaces/CBAPI/pages/914883002/REST+API+Modeling+Specification#Filter-Syntax)
3. **Property ID in `X-PROPERTY-ID` header**
4. **Response wrapped in `{data: [...]}`**
5. **Match by `operation.id`**, not top-level `id`
6. **All parameter values are strings** (proto `map<string, string>`)
7. **No server-side limit** on IDs; frontend caps at 100 (sort by date desc)
8. **Capture params:** `capturable_amount` and `currency`
9. **Capture not yet live** — Vova adding ~June 17 (PAYM-16632)
10. **`>100 IDs` alert is out of scope** — just cap silently (per Vova)

## Related Documents

- [PAYM-16579 implementation notes](paym-16579-auth-widget-prepilot-fixes.md)
- [PAYM-16745 context from June 11 meeting](paym-16745-fix-new-auth-widget-paym-16579.md)
- [PAYM-15999 architecture doc](../../PAYM-15999-authorization-drawer.md) (workspace root)
