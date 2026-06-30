# Auth Drawer — Remaining Work Plan

## Context

The authorization widget feature spans two epics:

- **PAYM-15999** (New Reservation Drawer: Authorization) — the original widget. All core tickets are code-complete. PR #586 (PAYM-16579 pre-pilot fixes) is open, approved, CI green, awaiting merge.
- **PAYM-16740** (Terminal Auths) — ships terminal authorization for Vacatia Group as a pilot. PAYM-16745 is the frontend piece touching the auth widget.

The team decided (June 11 meeting — Marcos, Cindy, Vova) to NOT build a new authorization list endpoint. Instead: keep pulling auth data from the existing credit card list + call a new PPS available-actions endpoint for action buttons. Vova deployed the REST endpoint to stage-us2 on June 16.

**Deadline:** June 23, 2026 (full thing released). June 30 is the Vacatia target.

## Ticket Status Map

| Ticket | Title | Status | Assignee | Notes |
|--------|-------|--------|----------|-------|
| PAYM-15999 | New Reservation Drawer: Authorization (Epic) | In Review | Andrew | Parent epic — all child work done |
| PAYM-16121 | Authorizations List View | Done | Andrew | Merged in PR #557 |
| PAYM-16122 | Authorization Actions: Capture & Void | Done | Andrew | Merged in PR #557 |
| PAYM-16312 | Loading indicator for Capture/Void | Done | Andrew | Merged in PR #557 |
| PAYM-16579 | Auth Widget Pre-Pilot Fixes | In Review | Andrew | **PR #586 — open, approved, CI green** |
| PAYM-16745 | [FE] Update Auth Widget for PPS endpoint | In Progress | Andrew | **Remaining work** |
| PAYM-16740 | Terminal Auths (Epic) | In Progress | — | Parent epic for terminal auth pilot |
| PAYM-16742 | [FE] Charge/Authorize radio buttons (Terminal) | In Review | Ruslan | Separate ticket, not Andrew's |
| PAYM-16743 | [BE] Update /connect/payment/add for terminal | In Progress | Vova | Backend work |
| PAYM-16744 | [BE] PPS available-actions endpoint | In Refinement | Vova | REST endpoint deployed to stage-us2 |
| PAYM-16632 | Implement Capture as available action in PPS | In Progress | Vova | Capture being wired up ~June 17 |

## What's Already Done

**PR #586 (PAYM-16579)** — 15 files, +1541/-100, approved by vaclav-horky. Contains:
- Toast notifications: 3DS suppression + rephrased non-3DS copy
- Widget display: "Total Capturable" label, pending 3DS exclusion from total, collapsed/expanded header amount toggle
- Capture modal: partial amount support with max validation + release warning
- Pending 3DS: grayed-out rows, hidden action menu
- Visual fix: stray divider from falsy VStack children
- Auto-refresh: `CreditCardsList` invalidation after payment creation
- **Deferred:** Backend-driven action availability (§6) — now addressed by PAYM-16745

## Remaining Implementation: PAYM-16745

### PPS Available-Actions API Contract (Confirmed — Deployed to stage-us2)

**Request:**
```
GET /payments-processing/v1/payments/actions?filters=id:in:<id1>,<id2>,<id3>
Authorization: Bearer <jwt>
X-PROPERTY-ID: <propertyId>
```

**Response:**
```json
{
  "data": [
    {
      "id": 242649217999552,
      "operation": {
        "id": 242649217999552,
        "type": "PAYMENT_OPERATION_PAYMENT"
      },
      "actions": [
        {
          "action": "void",
          "parameters": {
            "inventory_object_type": "reservation",
            "inventory_object_id": "216033472619136",
            "payment_method_code": "cards",
            "payment_id": "242649217999552",
            "property_id": "3325886182199318"
          }
        },
        {
          "action": "capture",
          "parameters": {
            "capturable_amount": "90.21",
            "currency": "USD",
            "inventory_object_id": "216033472619136",
            "inventory_object_type": "reservation",
            "payment_method_code": "cards",
            "payment_id": "242649217999552",
            "property_id": "3325886182199318"
          }
        }
      ]
    }
  ]
}
```

**Key contract rules** (from Slack thread G01ED169CQY/p1781199156215659):
- Match by `$.data[i].operation.id` (NOT top-level `$.data[i].id`)
- All parameter values are **strings** (proto `map<string, string>`)
- No server-side ID limit; frontend caps at 100 (sort by date desc, take first 100)
- Capture params include `capturable_amount` and `currency`; refund includes `refundable_amount` and `currency`
- `>100 IDs` alert is out of scope per Vova (just cap silently)

### Implementation Steps

#### Step 1: Stack on existing branch
Work on `feat/PAYM-16579-auth-widget-prepilot-fixes` (PR #586). All PAYM-16745 commits go on top.

#### Step 2: Register `terminal-auths` Feature Flag (if not already done)
- Register `feature.payment-processing.terminal-auths` in `mfd-common-permissions`
- Create LaunchDarkly flag (OFF all environments, DEVELOPMENT tag)
- PR against `dev` in mfd-common-permissions

#### Step 3: Create `useQueryAvailableActions` Hook
New file: `src/models/authorizations/useQueryAvailableActions.ts`

- Accept `paymentIds: string[]` and `propertyId: string`
- Sort IDs by date descending, take first 100
- Call `GET /payments-processing/v1/payments/actions?filters=id:in:<csv_ids>` with:
  - `Authorization: Bearer <jwt>` (from existing auth context)
  - `X-PROPERTY-ID: <propertyId>` header
- Parse response: build a `Map<string, AvailableAction[]>` keyed by `operation.id`
- Use React Query (`useQuery`) with appropriate cache key
- **Must not block initial widget render** — this is a secondary fetch that enriches the already-rendered auth list
- Gate the entire query behind `FeatureFlag.TerminalAuths`

#### Step 4: Define Types for Available Actions
New file or extend `src/models/authorizations/Authorization.ts`

```typescript
interface AvailableAction {
  action: string; // 'void' | 'capture' | 'refund'
  parameters: Record<string, string>;
}

interface PaymentActionsResponse {
  data: Array<{
    id: number;
    operation: { id: number; type: string };
    actions: AvailableAction[];
  }>;
}
```

#### Step 5: Update `AuthorizationsAccordionContent` for Server-Driven Actions
- Accept `availableActionsMap` as a prop (or use the hook internally)
- When flag ON: render action buttons from `availableActionsMap.get(authorization.paymentId)` instead of hardcoded Capture/Void
- When flag OFF: keep existing behavior (hardcoded actions from transaction status)
- If `actions[]` is empty for a payment: hide the action dropdown (same as pending 3DS behavior)

#### Step 6: Update Capture Flow for `capturable_amount`
- When flag ON and capture action is present in available actions:
  - Pre-populate the CaptureAuthorizationModal with `parameters.capturable_amount` (parse string to number)
  - Set currency from `parameters.currency`
  - Max validation against `capturable_amount` instead of the `price` field from credit card logs
- Execute via existing `POST /connect/payment/add` with `transaction_type: 'Capture'`. Extract `payment_id` → `parent_payment_id` and `capturable_amount` → `amount` from PPS parameters; pull `credit_card_id` from existing credit card data.

#### Step 7: Wire Up `ActionsSection` to Pass Available Actions
- In `ActionsSection.tsx`, call `useQueryAvailableActions` with payment IDs extracted from credit cards
- Pass the resulting map down to `AuthorizationsAccordionContent`
- The available-actions query should have `enabled: !!paymentIds.length && isTerminalAuthsEnabled`

#### Step 8: Handle Terminal Authorizations (No Stored Card)
- This is a future concern that becomes testable once terminal auth is in prod
- The current widget derives auth data from the credit card list — terminal auths without stored cards won't appear
- For the pilot: terminal auths that DO store a card will work with the existing credit card list flow
- For non-storable terminal auths: the available-actions endpoint already returns them, but the widget needs a separate data source (tracked separately or as a follow-up within this ticket once the data gap is confirmed)

#### Step 9: Tests
- Unit tests for `useQueryAvailableActions` (mock fetch, verify map construction, verify `operation.id` matching)
- Update `AuthorizationsAccordionContent` tests for server-driven actions (flag ON vs OFF)
- Test capture modal with `capturable_amount` from endpoint
- Coverage: maintain >=90% branch threshold

#### Step 10: Translation Keys
- Any new UI copy (unlikely — mostly reusing existing capture/void labels)
- Dispatch via `/cb-mfe:add-mfe-translations` if needed

## Verification Plan

### Build Verification
- `npm run build` passes in mfd-folio
- `npm run test` passes with >=90% branch coverage
- `npm run lint` passes
- PR CI checks green

### Functional Verification (Manual)
See the test plan document at `docs/tickets/paym/paym-16745-auth-widget-available-actions-test-plan.md`

## Current Code State (from exploration)

Key facts about the existing implementation:

- **ZERO** terminal auth or available-actions integration exists in mfd-folio
- `FeatureFlag.TerminalAuth` is registered in mfd-common-permissions (`@types` shows it) but never consumed in mfd-folio source
- All action buttons are **hardcoded** — `AuthorizationsAccordionContent` always renders "Capture Authorization" and "Void Authorization" menu items
- Capture mutation uses `POST /connect/payment/add` with `transaction_type: 'Capture'` — this is the legacy MFD endpoint, not PPS
- Void mutation uses same endpoint with `transaction_type: 'Void'`
- Authorization data derived from `useQueryInventoryCreditCardsList` → `useAuthorizationsFromCreditCards` (filters credit card logs for uncaptured auths)
- `CaptureAuthorizationModal` takes `authorizedAmount` (number) from the credit card log's `price` field
- The `availableActions` field on `Transaction` types in mfd-common is a separate system used by RefundPaymentDrawer/Deposits — not the authorization widget

## Files to Modify

| File | Change |
|------|--------|
| `repos/mfd-folio/src/models/authorizations/Authorization.ts` | Add `AvailableAction`, `PaymentActionsResponseItem`, `PaymentActionsResponse` types |
| `repos/mfd-folio/src/models/authorizations/useQueryAvailableActions.ts` | **NEW** — React Query hook calling `GET /payments-processing/v1/payments/actions` |
| `repos/mfd-folio/src/models/authorizations/index.ts` | Export new hook and types |
| `repos/mfd-folio/src/features/FolioTab/components/RightPanel/ActionsSection/ActionsSection.tsx` | Import `useQueryAvailableActions`, extract payment IDs from authorizations, call hook gated on TerminalAuths flag, pass `availableActionsMap` to `AuthorizationsAccordionContent` |
| `repos/mfd-folio/src/features/FolioTab/components/RightPanel/ActionsSection/components/AuthorizationsAccordionContent.tsx` | Accept optional `availableActionsMap` prop; when present, render action buttons from map instead of hardcoded; update capture to use `capturable_amount` from params |
| `repos/mfd-folio/src/features/FolioTab/components/RightPanel/ActionsSection/components/CaptureAuthorizationModal.tsx` | Add optional `capturableAmount`/`currency` props from endpoint params; when provided, use these instead of credit card log values |
| `repos/mfd-folio/src/features/FolioTab/components/RightPanel/ActionsSection/useActionSectionAvailability.ts` | No change needed — `TerminalAuths` flag gates available-actions fetch, not widget visibility |
| Test files | New tests for `useQueryAvailableActions`; updated tests for server-driven action rendering |

## Decisions

1. **PR #586:** Stack PAYM-16745 work on the same branch (`feat/PAYM-16579-auth-widget-prepilot-fixes`). PR #586 stays open and grows.

2. **Capture execution path:** Use the existing `POST /connect/payment/add` endpoint. The [Slack thread](https://cloudbeds.slack.com/archives/G01ED169CQY/p1781199156215659) and the call transcript (the authoritative sources) exclusively discuss the PPS available-actions GET endpoint — which actions to show and with what parameters. Neither source introduces or references a new execution endpoint. The execution path isn't discussed because it isn't changing.

   The PPS `parameters` map provides the data needed to build the legacy request: extract `payment_id` → `parent_payment_id`, `capturable_amount` → `amount`, `payment_method_code` → `payment_method`, and pull `credit_card_id` from the existing credit card data.

   **From the call:** Frontend should be ready for all action types (server-driven visibility), can code against mock data, can release behind flag before capture is live on backend. Vova expected capture actions in PPS response "in a few hours" (as of June 17).

3. **Loading state:** Render action buttons as disabled placeholders while the available-actions fetch is in-flight, then swap in real buttons when the data arrives. This avoids layout shift while making it clear something is loading. (PAYM-16745 open question — will validate with Marcos/Cindy if needed)

## Open Question (for backend)

- **Capture action timing:** Vova said capture would be ready "in a few hours" (as of June 17 call). Verify capture actions now appear in the PPS available-actions response on stage-us2. If not yet, code against mock data and release behind flag — capture button will auto-appear when backend adds it (FR-3: server-driven visibility).

## Key Insight from Call Transcript

Vova explicitly told Andrew: "your JavaScript should be ready for all options... You don't need the exact response to develop this code. You can do this with test, with mock data." This means:
- Code the full capture modal + all action types now (mock data for capture)
- Release behind `terminal-auths` flag — safe to merge even without capture on backend
- Demonstrate results once Vova deploys capture to stage-us2
- Ping Vova immediately with any blockers (he said this is high priority)
