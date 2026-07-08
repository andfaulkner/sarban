# PAYM-16950: Implement Cancel Action in Authorization Widget — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Register the PPS `cancel` action in the mfd-folio authorization widget's action registry so pending authorizations render a Cancel option, and re-base the greyed-row / capturable-total logic on the presence of the `capture` action instead of authorization status.

**Architecture:** All work lands in mfd-folio on a branch off `feat/PAYM-16841-refactor-auth-widget` (the action-registry refactor, PR #668). The refactor made this deliberately small: one registry entry in `src/models/authorizations/actionRegistry.ts`, one new mutation hook, one handler wired into `useAuthorizationWidgetData`. The dropdown UI is registry-driven and needs no change to render the new action. The scope addition from the Jira comment (2026-07-06) moves the greyed-row basis from `availableActions.length === 0` to "lacks the `capture` action", with a status-based fallback for payments beyond the available-actions request limit.

**Tech Stack:** React + TypeScript, React Query via `mfdCommon/Libs` `useMutation`/`useQueryGet`, Jest + React Testing Library, Biome for lint.

**Ticket:** [PAYM-16950](https://cloudbeds.atlassian.net/browse/PAYM-16950) · Parent epic: PAYM-15999 · Builds on: PAYM-16841 ([PR #668](https://github.com/cloudbeds/mfd-folio/pull/668))

---

## Repo / Branch Setup

- Repo: `repos/mfd-folio`
- Base branch: `feat/PAYM-16841-refactor-auth-widget` (NOT `dev` — this work depends on the action registry that only exists on the refactoring branch)
- Working branch: `feat/PAYM-16950-cancel-auth-action`
- PR base: `feat/PAYM-16841-refactor-auth-widget` (retarget to `dev` if #668 merges first)

```bash
cd repos/mfd-folio
git fetch origin
git checkout feat/PAYM-16841-refactor-auth-widget
git pull
git checkout -b feat/PAYM-16950-cancel-auth-action
```

Verification commands used throughout (run from `repos/mfd-folio`):

```bash
npm run lint        # biome check
npm run lint:ts     # tsc --noEmit
npm test -- <path>  # jest
```

---

## File Structure

| File | Action | Responsibility |
|------|--------|----------------|
| `src/models/authorizations/useMutationCancelAuthorization.ts` | Create | Cancel mutation — endpoint isolated here so the Task 0 answer changes only this file |
| `src/models/authorizations/actionRegistry.ts` | Modify | Add `cancel` entry (label, toast, icon, confirmation) |
| `src/models/authorizations/index.ts` | Modify | Export new mutation hook |
| `src/models/authorizations/EnrichedAuthorization.ts` | Modify | Add `isCapturable` display flag |
| `src/models/authorizations/useAuthorizationsWithActions.ts` | Modify | Status-based fallback for payments beyond the actions-request limit |
| `src/models/authorizations/useQueryAvailableActions.ts` | Modify | Export `MAX_PAYMENT_IDS` |
| `src/features/FolioTab/components/RightPanel/ActionsSection/hooks/useAuthorizationWidgetData.ts` | Modify | Wire cancel handler; compute `isCapturable`; re-base `capturableTotal`; extract shared mutation callbacks |
| `src/features/FolioTab/components/RightPanel/ActionsSection/components/AuthorizationsAccordionContent.tsx` | Modify | Grey rows on `!isCapturable` instead of empty actions |
| `src/features/FolioTab/components/RightPanel/ActionsSection/hooks/__tests__/useAuthorizationWidgetData.test.ts` | Test | Cancel handler behaviour, capturable-total re-basing |
| `src/models/authorizations/__tests__/useAuthorizationsWithActions.test.ts` | Test | Request-limit fallback |
| `src/features/FolioTab/components/RightPanel/ActionsSection/components/__tests__/AuthorizationsAccordionContent.test.tsx` | Test | Cancel menu item renders; grey/dropdown independence |

---

## Task 0: Resolve Open Questions (blocking for merge, not for starting)

These come straight from the ticket and the Jira scope-addition comment. Tasks 1–6 are structured so the answers change at most one file each.

- [ ] **Q1 — Cancel mutation endpoint (ask Vova).** Verified during planning: the MFD backend's `TransactionType` (`repos/mfd/classes/Core/Payment/Models/TransactionType.php`) has **no `Cancel` constant** — the legacy `/connect/payment/add` endpoint used by capture/void cannot accept a cancel type as-is. The PPS available-actions `parameters` map (`inventory_object_type`, `inventory_object_id`, `payment_method_code`, `payment_id`, `property_id`) suggests a purpose-built mutation. Ask Vova: does cancel go to the legacy endpoint as a `Void`, or to a PPS endpoint (e.g. `POST /payments-processing/v1/payments/{id}/cancel`)? **Default assumption in Task 1: legacy endpoint with `transaction_type: 'Void'`.** If wrong, only `useMutationCancelAuthorization.ts` changes.
- [ ] **Q2 — Confirmation dialog copy (ask Cindy).** Ticket requires a confirmation dialog; copy TBC. **Default in Task 2:** title `confirm`, message `payments/cancel_authorization_confirmation` = "Are you sure you want to cancel this authorization?", confirm button `yes` — mirroring void.
- [ ] **Q3 — Greyed-row design rule (ask Cindy).** Per the PR #668 review thread, "greyed = not capturable" is a carry-through of dev behaviour, not a confirmed design decision. Confirm before merging Task 5 (the change is still worth building — it is the stated basis in the Jira comment).
- [ ] **Q4 — Feature flag.** Ticket allows reusing `feature.payment-processing.terminal-auths` or adding a new flag. **Default: reuse `FeatureFlag.TerminalAuth`, no new gating code needed** — the available-actions query only runs when that flag is on, and the flag-off `DEFAULT_ACTIONS` list contains only `capture`/`void`, so `cancel` can never render with the flag off. Confirm product doesn't want a separate flag.

Record the answers in this file when they arrive.

---

## Task 1: Cancel Mutation Hook

**Files:**
- Create: `src/models/authorizations/useMutationCancelAuthorization.ts`
- Modify: `src/models/authorizations/index.ts`

The existing mutation hooks (`useMutationVoidAuthorization`, `useMutationCaptureAuthorization`) have no standalone tests — they are covered through the widget-data hook tests (Task 3). Follow that pattern.

- [ ] **Step 1: Create the hook**

Per ticket requirement 2, the payload carries the full `parameters` map from the PPS available-actions response. The `transaction_type: 'Void'` is the Task 0/Q1 default assumption — the endpoint decision only ever touches this file.

```ts
// src/models/authorizations/useMutationCancelAuthorization.ts
import { CookieManager, RqQueryKey, useMutation } from 'mfdCommon/Libs';
import { CookieKey } from 'mfdCommon/Models';

type CancelAuthorizationPayload = {
  propertyId: string;
  paymentId: string;
  /**
   * Full parameters map from the PPS available-actions `cancel` entry
   * (inventory_object_type, inventory_object_id, payment_method_code, ...).
   */
  parameters: Record<string, string>;
};

type ApiCancelPayload = {
  payment: string;
  inventory_object: string;
  property_id: string;
  csrf_accessa?: string;
  suppress_client_errors: string;
};

/**
 * Cancels a pending authorization. The payload is built from the PPS
 * available-actions parameters map, so pointing this at a different backend
 * endpoint changes only this file.
 */
export function useMutationCancelAuthorization() {
  return useMutation<CancelAuthorizationPayload, ApiCancelPayload>({
    mutationKey: '/connect/payment/add',
    isDataUrlEncoded: true,
    queriesToInvalidateOnSuccess: [
      RqQueryKey.CreditCardsList,
    ],
    transform: payload => ({
      payment: JSON.stringify({
        property_id: payload.propertyId,
        transaction_type: 'Void',
        parent_payment_id: payload.paymentId,
        payment_method: payload.parameters.payment_method_code ?? 'cards',
      }),
      inventory_object: JSON.stringify({
        type: payload.parameters.inventory_object_type ?? 'reservation',
        id: payload.parameters.inventory_object_id ?? '',
      }),
      property_id: payload.propertyId,
      csrf_accessa: CookieManager.get(CookieKey.CrossSiteRequestForgery),
      suppress_client_errors: 'true',
    }),
  });
}
```

- [ ] **Step 2: Export from the barrel**

In `src/models/authorizations/index.ts`, add after the capture-mutation export line:

```ts
export * from './useMutationCancelAuthorization';
```

- [ ] **Step 3: Verify typecheck passes**

Run: `npm run lint:ts`
Expected: no errors.

- [ ] **Step 4: Commit**

```bash
git add src/models/authorizations/useMutationCancelAuthorization.ts src/models/authorizations/index.ts
git commit -m "feat(authorizations): PAYM-16950 add cancel authorization mutation hook" \
  -m "Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

## Task 2: Register `cancel` in the Action Registry

**Files:**
- Modify: `src/models/authorizations/actionRegistry.ts`

Note the ripple: `ActionName = keyof typeof ACTION_REGISTRY`, and `useAuthorizationWidgetData` declares `actionHandlers: Record<ActionName, ...>` — so adding the registry entry makes `tsc` fail until Task 3 wires the handler. Tasks 2 and 3 are committed together at the end of Task 3.

- [ ] **Step 1: Add the registry entry**

In `src/models/authorizations/actionRegistry.ts`, change the icon import and add the `cancel` entry after `void`:

```ts
import { BanIcon, CheckIcon, UndoIcon } from 'mfdCommon/ui-library';
```

```ts
  cancel: {
    label: lang('payments/cancel_authorization'),
    successTitle: lang('payments/authorization_canceled'),
    icon: UndoIcon,
    isDestructive: true,
    confirmation: {
      title: lang('confirm'),
      message: lang('payments/cancel_authorization_confirmation'),
      confirmButtonLabel: lang('yes'),
    },
  },
```

(`UndoIcon` is already used 13× in mfd-folio. Swap if UX prefers another glyph — one-line change.)

- [ ] **Step 2: Confirm the expected typecheck failure**

Run: `npm run lint:ts`
Expected: FAIL — `actionHandlers` in `useAuthorizationWidgetData.ts` is missing property `cancel`. This proves the registry pattern forces handler completeness. Proceed to Task 3.

---

## Task 3: Wire the Cancel Handler into `useAuthorizationWidgetData`

**Files:**
- Modify: `src/features/FolioTab/components/RightPanel/ActionsSection/hooks/useAuthorizationWidgetData.ts`
- Test: `src/features/FolioTab/components/RightPanel/ActionsSection/hooks/__tests__/useAuthorizationWidgetData.test.ts`

- [ ] **Step 1: Write the failing tests**

Add to `useAuthorizationWidgetData.test.ts`. First a builder near `buildAuthorization`:

```ts
const buildCancelOnlyAuthorization = (): AuthorizationWithActions =>
  buildAuthorization({
    status: AuthorizationStatus.Pending,
    availableActions: [
      {
        action: 'cancel',
        parameters: {
          inventory_object_type: 'reservation',
          inventory_object_id: 'booking-1',
          payment_method_code: 'cards',
          payment_id: 'pay-1',
          property_id: 'prop-1',
        },
      },
    ],
  });
```

Then the behaviour tests (alongside the void tests):

```ts
it('handleAction for cancel shows confirmation and calls mutation', async () => {
  mockShowConfirmDialog.mockResolvedValue(true);
  setupAuthorizations([
    buildCancelOnlyAuthorization(),
  ]);

  const { result } = renderHook(() => useAuthorizationWidgetData(defaultParams));
  const authorization = result.current.authorizations[0];

  await act(async () => {
    result.current.handleAction('cancel', authorization);
  });

  expect(mockShowConfirmDialog).toHaveBeenCalledWith(
    expect.objectContaining({
      title: 'confirm',
      message: 'payments/cancel_authorization_confirmation',
    }),
  );
});

it('handleAction for cancel does not mutate when confirmation is declined', async () => {
  mockShowConfirmDialog.mockResolvedValue(false);
  setupAuthorizations([
    buildCancelOnlyAuthorization(),
  ]);

  const { result } = renderHook(() => useAuthorizationWidgetData(defaultParams));
  const authorization = result.current.authorizations[0];

  await act(async () => {
    result.current.handleAction('cancel', authorization);
  });

  expect(result.current.authorizations.some(auth => auth.isProcessing)).toBe(false);
});
```

And inside the existing `describe('mutation callbacks')` block:

```ts
it('cancel onSuccess clears processing state and shows success toast', async () => {
  setupMutationMock('success');
  mockShowConfirmDialog.mockResolvedValue(true);
  setupAuthorizations([
    buildCancelOnlyAuthorization(),
  ]);

  const { result } = renderHook(() => useAuthorizationWidgetData(defaultParams));
  const authorization = result.current.authorizations[0];

  await act(async () => {
    result.current.handleAction('cancel', authorization);
  });

  expect(result.current.authorizations[0].isProcessing).toBe(false);
  expect(mockNotify).toHaveBeenCalledWith(
    expect.objectContaining({
      status: 'success',
    }),
  );
});

it('cancel onError clears processing state and shows error toast', async () => {
  setupMutationMock('error');
  mockShowConfirmDialog.mockResolvedValue(true);
  setupAuthorizations([
    buildCancelOnlyAuthorization(),
  ]);

  const { result } = renderHook(() => useAuthorizationWidgetData(defaultParams));
  const authorization = result.current.authorizations[0];

  await act(async () => {
    result.current.handleAction('cancel', authorization);
  });

  expect(result.current.authorizations[0].isProcessing).toBe(false);
  expect(mockNotify).toHaveBeenCalledWith(
    expect.objectContaining({
      status: 'error',
    }),
  );
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- src/features/FolioTab/components/RightPanel/ActionsSection/hooks/__tests__/useAuthorizationWidgetData.test.ts`
Expected: FAIL (TypeScript: `'cancel'` not assignable / missing handler).

- [ ] **Step 3: Implement the handler**

In `useAuthorizationWidgetData.ts`:

3a. Extend the models import:

```ts
import {
  ACTION_REGISTRY,
  type ActionName,
  AuthorizationStatus,
  type EnrichedAuthorization,
  useAuthorizationsWithActions,
  useMutationCancelAuthorization,
  useMutationCaptureAuthorization,
  useMutationVoidAuthorization,
} from '@/models';
```

3b. Instantiate the mutation next to the existing two:

```ts
const { mutate: cancelAuthorization } = useMutationCancelAuthorization();
```

3c. Extract shared success/error callbacks (DRY — void, capture, and cancel all repeat this pair). Place after `removePending`:

```ts
const buildMutationCallbacks = useCallback(
  (authorizationId: string, successTitle: string) => ({
    onSuccess: () => {
      removePending(authorizationId);
      notify({
        status: 'success',
        title: successTitle,
      });
    },
    onError: () => {
      removePending(authorizationId);
      notify({
        status: 'error',
        title: lang('error'),
        description: lang('an_error_has_occurred'),
      });
    },
  }),
  [
    notify,
    removePending,
  ],
);
```

3d. Refactor `executeVoid` to use it — the body becomes:

```ts
const executeVoid = useCallback(
  async (authorization: EnrichedAuthorization) => {
    const config = ACTION_REGISTRY.void;
    if (config.confirmation) {
      const isConfirmed = await showConfirmDialog({
        title: config.confirmation.title,
        message: config.confirmation.message,
        confirmButtonLabel: config.confirmation.confirmButtonLabel,
      });
      if (!isConfirmed) return;
    }

    addPending(authorization.authorizationId);
    voidAuthorization(
      {
        cardId: authorization.cardId,
        amount: authorization.amount,
        propertyId,
        paymentId: authorization.paymentId,
        bookingId,
        groupProfileId,
      },
      buildMutationCallbacks(authorization.authorizationId, config.successTitle),
    );
  },
  [
    voidAuthorization,
    propertyId,
    bookingId,
    groupProfileId,
    showConfirmDialog,
    addPending,
    buildMutationCallbacks,
  ],
);
```

3e. Add `executeCancel` after `executeVoid`:

```ts
const executeCancel = useCallback(
  async (authorization: EnrichedAuthorization) => {
    const config = ACTION_REGISTRY.cancel;
    if (config.confirmation) {
      const isConfirmed = await showConfirmDialog({
        title: config.confirmation.title,
        message: config.confirmation.message,
        confirmButtonLabel: config.confirmation.confirmButtonLabel,
      });
      if (!isConfirmed) return;
    }

    const parameters =
      authorization.availableActions.find(availableAction => availableAction.action === 'cancel')?.parameters ?? {};

    addPending(authorization.authorizationId);
    cancelAuthorization(
      {
        propertyId,
        paymentId: authorization.paymentId,
        parameters,
      },
      buildMutationCallbacks(authorization.authorizationId, config.successTitle),
    );
  },
  [
    cancelAuthorization,
    propertyId,
    showConfirmDialog,
    addPending,
    buildMutationCallbacks,
  ],
);
```

3f. Register it in `actionHandlers`:

```ts
const actionHandlers: Record<ActionName, (authorization: EnrichedAuthorization) => void> = useMemo(
  () => ({
    capture: authorization => {
      const capturableAmount = authorization.availableActions?.find(action => action.action === 'capture')?.parameters
        .capturable_amount;
      executeCapture(authorization, capturableAmount ? parseFloat(capturableAmount) : undefined);
    },
    void: authorization => executeVoid(authorization),
    cancel: authorization => executeCancel(authorization),
  }),
  [
    executeCapture,
    executeVoid,
    executeCancel,
  ],
);
```

3g. Refactor `handleCaptureSubmit` to use `buildMutationCallbacks` the same way (replace its inline `onSuccess`/`onError` object with `buildMutationCallbacks(captureTarget.authorizationId, config.successTitle)` and update its dependency array: remove `notify`/`removePending`, add `buildMutationCallbacks`).

- [ ] **Step 4: Run tests and typecheck**

Run: `npm test -- src/features/FolioTab/components/RightPanel/ActionsSection/hooks/__tests__/useAuthorizationWidgetData.test.ts && npm run lint:ts`
Expected: PASS (all existing void/capture tests still green — the callback refactor is behaviour-neutral).

- [ ] **Step 5: Lint and commit Tasks 2+3 together**

```bash
npm run lint
git add src/models/authorizations/actionRegistry.ts \
  src/features/FolioTab/components/RightPanel/ActionsSection/hooks/useAuthorizationWidgetData.ts \
  src/features/FolioTab/components/RightPanel/ActionsSection/hooks/__tests__/useAuthorizationWidgetData.test.ts
git commit -m "feat(authorizations): PAYM-16950 register cancel action in authorization widget" \
  -m "Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

## Task 4: Dropdown Rendering Test (no component change)

**Files:**
- Test: `src/features/FolioTab/components/RightPanel/ActionsSection/components/__tests__/AuthorizationsAccordionContent.test.tsx`

`AuthorizationActionsDropdown` maps `availableActions` through `ACTION_REGISTRY`, so the Cancel item renders with zero component changes. Lock that in with a test — follow the existing test file's mock/render setup (it already mocks `mfdCommon/*` and renders `AuthorizationsAccordionContent` with a `data` prop).

- [ ] **Step 1: Write the test**

Using the file's existing helpers for building `AuthorizationWidgetData` (mirror how the capture/void menu-item tests build their data — reuse the same builder and render util already in that file):

```tsx
it('renders a Cancel menu item when PPS returns the cancel action', async () => {
  const data = buildWidgetData({
    authorizations: [
      buildEnrichedAuthorization({
        status: AuthorizationStatus.Pending,
        availableActions: [
          {
            action: 'cancel',
            parameters: {},
          },
        ],
      }),
    ],
  });

  render(<AuthorizationsAccordionContent data={data} />);

  await userEvent.click(screen.getByLabelText('Authorization actions'));

  expect(screen.getByText('payments/cancel_authorization')).toBeInTheDocument();
});

it('invokes handleAction with cancel when the Cancel menu item is clicked', async () => {
  const handleAction = jest.fn();
  const authorization = buildEnrichedAuthorization({
    status: AuthorizationStatus.Pending,
    availableActions: [
      {
        action: 'cancel',
        parameters: {},
      },
    ],
  });
  const data = buildWidgetData({
    authorizations: [
      authorization,
    ],
    handleAction,
  });

  render(<AuthorizationsAccordionContent data={data} />);

  await userEvent.click(screen.getByLabelText('Authorization actions'));
  await userEvent.click(screen.getByText('payments/cancel_authorization'));

  expect(handleAction).toHaveBeenCalledWith('cancel', authorization);
});
```

Adapt builder names (`buildWidgetData`, `buildEnrichedAuthorization`) to whatever the existing test file actually calls them — extend the existing builders rather than adding parallel ones. Note: after Task 5 the enriched builder must also set `isCapturable: false` for these rows.

- [ ] **Step 2: Run the test file**

Run: `npm test -- src/features/FolioTab/components/RightPanel/ActionsSection/components/__tests__/AuthorizationsAccordionContent.test.tsx`
Expected: PASS immediately (registry-driven rendering) — if it fails, the registry entry or test setup is wrong, not the component.

- [ ] **Step 3: Commit**

```bash
git add src/features/FolioTab/components/RightPanel/ActionsSection/components/__tests__/AuthorizationsAccordionContent.test.tsx
git commit -m "test(authorizations): PAYM-16950 cover cancel menu item rendering" \
  -m "Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

## Task 5: Re-base Greyed Row + Capturable Total on the `capture` Action

Scope addition from the Jira comment (2026-07-06, PR #668 review / Vova at standup): once cancel is handled, `availableActions.length === 0` stops meaning "not capturable" — a pending auth with `[cancel]` would un-grey. Grey and total must key on **absence of the `capture` action specifically**. Gated on Task 0/Q3 (Cindy confirms "greyed = not capturable").

**Files:**
- Modify: `src/models/authorizations/EnrichedAuthorization.ts`
- Modify: `src/features/FolioTab/components/RightPanel/ActionsSection/hooks/useAuthorizationWidgetData.ts`
- Modify: `src/features/FolioTab/components/RightPanel/ActionsSection/components/AuthorizationsAccordionContent.tsx`
- Test: `src/features/FolioTab/components/RightPanel/ActionsSection/hooks/__tests__/useAuthorizationWidgetData.test.ts`
- Test: `src/features/FolioTab/components/RightPanel/ActionsSection/components/__tests__/AuthorizationsAccordionContent.test.tsx`

- [ ] **Step 1: Write the failing hook tests**

In `useAuthorizationWidgetData.test.ts`:

```ts
it('marks authorizations without a capture action as not capturable', () => {
  setupAuthorizations([
    buildAuthorization(),
    buildCancelOnlyAuthorization(),
  ]);

  const { result } = renderHook(() => useAuthorizationWidgetData(defaultParams));

  expect(result.current.authorizations[0].isCapturable).toBe(true);
  expect(result.current.authorizations[1].isCapturable).toBe(false);
});

it('excludes cancel-only authorizations from the capturable total', () => {
  setupAuthorizations([
    buildAuthorization({
      amount: 100,
    }),
    buildCancelOnlyAuthorization(),
  ]);

  const { result } = renderHook(() => useAuthorizationWidgetData(defaultParams));

  expect(result.current.capturableTotal).toBe(100);
});

it('keeps the pending label status-derived even when actions are present', () => {
  setupAuthorizations([
    buildCancelOnlyAuthorization(),
  ]);

  const { result } = renderHook(() => useAuthorizationWidgetData(defaultParams));

  expect(result.current.authorizations[0].statusLabel).toBe('payments/pending');
});
```

(`buildCancelOnlyAuthorization` sets `amount: 100` via the base builder — the total test passes only if the cancel-only row is excluded, i.e. expected total is 100, not 200.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `npm test -- src/features/FolioTab/components/RightPanel/ActionsSection/hooks/__tests__/useAuthorizationWidgetData.test.ts`
Expected: FAIL — `isCapturable` is `undefined`, so both `isCapturable` assertions fail. (The capturable-total test passes even before the change — the old status rule also excludes pending rows — it's there as a regression lock for the new basis.)

- [ ] **Step 3: Add `isCapturable` to the enriched model**

In `src/models/authorizations/EnrichedAuthorization.ts`, add to the type:

```ts
  /**
   * Whether PPS offers the `capture` action for this authorization. Drives
   * the greyed row styling and the capturable total. Independent of whether
   * other actions exist - a pending authorization can be non-capturable yet
   * still offer `cancel`.
   */
  isCapturable: boolean;
```

- [ ] **Step 4: Compute it in the enrichment and re-base the total**

In `useAuthorizationWidgetData.ts`, the enrichment memo becomes:

```ts
const authorizations = useMemo(
  () =>
    resolvedAuthorizations.map(authorization => ({
      ...authorization,
      isProcessing: pendingIds.has(authorization.authorizationId),
      statusLabel: statusLabels[authorization.status],
      isCapturable: authorization.availableActions.some(availableAction => availableAction.action === 'capture'),
    })),
  [
    resolvedAuthorizations,
    pendingIds,
  ],
);
```

And `capturableTotal` re-keys on it (this replaces the `status !== Pending` gate — Jira comment point 1):

```ts
const capturableTotal = useMemo(
  () =>
    authorizations
      .filter(authorization => authorization.isCapturable)
      .reduce((sum, authorization) => sum + authorization.amount, 0),
  [
    authorizations,
  ],
);
```

`AuthorizationStatus` may now be unused in the import if `statusLabels` is the only remaining user — it is still used there; leave it.

- [ ] **Step 5: Grey the row on `!isCapturable`**

In `AuthorizationsAccordionContent.tsx`, `AuthorizationRow`:

```ts
const { isProcessing, cardBrand, cardLast4, cardholderName, amount, statusLabel, availableActions, isCapturable } =
  authorization;
const isGreyedOut = !isCapturable;
```

The dropdown condition (`availableActions.length > 0`) is unchanged — grey styling and action availability are now independent, which is the whole point: a pending auth with `[cancel]` renders greyed *and* has a working actions menu.

- [ ] **Step 6: Write the failing component test for grey/dropdown independence**

In `AuthorizationsAccordionContent.test.tsx` (adapt to the file's existing assertions for greyed styling — it already tests the greyed state; extend that pattern):

```tsx
it('greys a cancel-only row but still renders its actions dropdown', () => {
  const data = buildWidgetData({
    authorizations: [
      buildEnrichedAuthorization({
        status: AuthorizationStatus.Pending,
        isCapturable: false,
        availableActions: [
          {
            action: 'cancel',
            parameters: {},
          },
        ],
      }),
    ],
  });

  render(<AuthorizationsAccordionContent data={data} />);

  expect(screen.getByLabelText('Authorization actions')).toBeInTheDocument();
  // Assert grey styling the same way the existing greyed-row test does
  // (opacity/bg assertion on the row container).
});
```

Update existing tests: any enriched-authorization builder defaults need `isCapturable: true` for capture/void rows, `false` for empty-action rows, so prior greyed-row tests keep passing with the new basis.

- [ ] **Step 7: Run both test files and typecheck**

Run: `npm test -- src/features/FolioTab/components/RightPanel/ActionsSection && npm run lint:ts`
Expected: PASS.

- [ ] **Step 8: Lint and commit**

```bash
npm run lint
git add src/models/authorizations/EnrichedAuthorization.ts \
  src/features/FolioTab/components/RightPanel/ActionsSection
git commit -m "feat(authorizations): PAYM-16950 key greyed rows and capturable total on capture action" \
  -m "Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

## Task 6: Status Fallback for Payments Beyond the Actions-Request Limit

Jira comment point 2: `useQueryAvailableActions` only requests the first 100 payment ids (`MAX_PAYMENT_IDS`), and ids missing from the response resolve to `[]`. With the Task 5 basis, an actions-derived grey would render *coverage gaps* as greyed rows. Fix: ids that were never sent to PPS fall back to the status-derived rule (the same one the flag-off path uses) instead of `[]`.

**Files:**
- Modify: `src/models/authorizations/useQueryAvailableActions.ts`
- Modify: `src/models/authorizations/useAuthorizationsWithActions.ts`
- Test: `src/models/authorizations/__tests__/useAuthorizationsWithActions.test.ts`

- [ ] **Step 1: Write the failing test**

In `useAuthorizationsWithActions.test.ts` (follow the file's existing mock setup for `useQueryInventoryCreditCardsList` / `useQueryAvailableActions` / feature flag):

```ts
it('falls back to status-derived actions for payments beyond the actions request limit', () => {
  // 101 authorizations: ids pay-1 ... pay-101, all Active.
  // Mock the actions map to contain entries only for the first 100 ids
  // (each with [{ action: 'capture', parameters: {} }]), TerminalAuth ON.
  const authorizations = buildAuthorizations(101);
  setupCreditCards(authorizations);
  setupActionsMap(authorizations.slice(0, 100), [
    {
      action: 'capture',
      parameters: {},
    },
  ]);

  const { result } = renderHook(() => useAuthorizationsWithActions(defaultParams));

  const last = result.current.authorizations[100];
  // Not queried -> status fallback (Active -> default capture/void), NOT [].
  expect(last.availableActions).toEqual([
    {
      action: 'capture',
      parameters: {},
    },
    {
      action: 'void',
      parameters: {},
    },
  ]);
});
```

Adapt builder/setup helper names to the existing test file's helpers; add a count-based builder if one doesn't exist.

- [ ] **Step 2: Run test to verify it fails**

Run: `npm test -- src/models/authorizations/__tests__/useAuthorizationsWithActions.test.ts`
Expected: FAIL — the 101st authorization gets `[]`.

- [ ] **Step 3: Export the limit**

In `src/models/authorizations/useQueryAvailableActions.ts`:

```ts
export const MAX_PAYMENT_IDS = 100;
```

- [ ] **Step 4: Implement the fallback**

In `src/models/authorizations/useAuthorizationsWithActions.ts`:

4a. Import the limit:

```ts
import { MAX_PAYMENT_IDS, useQueryAvailableActions } from './useQueryAvailableActions';
```

4b. Extend `resolveAvailableActions`:

```ts
function resolveAvailableActions(
  authorization: Authorization,
  actionsMap: AvailableActionsMap | undefined,
  isTerminalAuthEnabled: boolean,
  isInActionsRequest: boolean,
): AvailableAction[] {
  if (isTerminalAuthEnabled && isInActionsRequest) {
    return actionsMap?.get(authorization.paymentId) ?? [];
  }
  return authorization.status === AuthorizationStatus.Pending ? [] : DEFAULT_ACTIONS;
}
```

4c. In the hook body, compute the queried set and pass membership through (after the `paymentIds` memo):

```ts
const queriedPaymentIds = useMemo(
  () =>
    new Set(
      paymentIds.slice(0, MAX_PAYMENT_IDS),
    ),
  [
    paymentIds,
  ],
);
```

and in the `authorizations` memo:

```ts
return rawAuthorizations.map(authorization => ({
  ...authorization,
  availableActions: resolveAvailableActions(
    authorization,
    availableActionsMap,
    isTerminalAuthEnabled,
    queriedPaymentIds.has(authorization.paymentId),
  ),
}));
```

with `queriedPaymentIds` added to that memo's dependency array.

4d. Update the JSDoc on `useAuthorizationsWithActions` to mention the fallback: payments beyond the first `MAX_PAYMENT_IDS` resolve via the status-derived default rather than the PPS response.

- [ ] **Step 5: Run tests and typecheck**

Run: `npm test -- src/models/authorizations && npm run lint:ts`
Expected: PASS (existing `resolveAvailableActions`-dependent tests unaffected — every id in those tests is within the first 100).

- [ ] **Step 6: Lint and commit**

```bash
npm run lint
git add src/models/authorizations
git commit -m "fix(authorizations): PAYM-16950 status fallback for payments beyond actions request limit" \
  -m "Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

## Task 7: Translations

Three new keys are introduced in Task 2. **Never edit `mfd-translations/lang/*.json` by hand** — dispatch via the skill.

- [ ] **Step 1: Invoke `/cb-mfe:add-mfe-translations`** (git-diff mode, from the feature branch). It auto-discovers the new `lang('...')` keys and dedupes against live `en_US.json`. Provide these English values (Q2 copy — adjust if Cindy's copy differs):

| Key | English value |
|-----|---------------|
| `payments/cancel_authorization` | Cancel Authorization |
| `payments/authorization_canceled` | Authorization canceled |
| `payments/cancel_authorization_confirmation` | Are you sure you want to cancel this authorization? |

- [ ] **Step 2: Verify the `sync-translations.yaml` dispatch on `cloudbeds/mfd-lang` succeeded** (the skill reports the run URL; check it completes green).

---

## Task 8: Final Verification and PR

- [ ] **Step 1: Full local verification**

```bash
npm run lint && npm run lint:ts && npm test
```

Expected: all green. If the repo enforces coverage thresholds (`test:coverage`), run it and add coverage where short.

- [ ] **Step 2: Runtime verification** — invoke `/verify` (per workspace rules, exercise the change end-to-end): TerminalAuth flag on, a reservation with a pending authorization on staging, confirm the Cancel item renders, confirmation dialog appears, and the row is greyed while still exposing the dropdown. `localStorage.devEnabledFeatures = 'feature.payment-processing.terminal-auths'` enables the flag locally.

- [ ] **Step 3: Create the PR with `/create-pr`** — base branch `feat/PAYM-16841-refactor-auth-widget`. Note in the PR body that the mutation endpoint follows the Task 0/Q1 confirmation and the greyed-row basis follows Q3.

- [ ] **Step 4: Move PAYM-16950 to In Progress / link the PR** in Jira.

---

## Explicitly Out of Scope

- Changing PR #668 — it stays behaviour-parity; this branch builds on top of it (per the Jira comment: "this is the ticket where the pending gate gets replaced").
- Backend/PPS changes — if Q1 reveals no backend cancel endpoint exists yet, that's a new backend ticket and this ticket's mutation hook waits on it.
- New feature flag creation — only if Q4 answer demands it (then: `/cb:create-launch-darkly-flag` + `/cb-mfe:register-launch-darkly-flag-common-permission`).

## Requirement Traceability

| Ticket requirement | Task |
|---|---|
| 1. Register cancel in actionRegistry (endpoint, dialog copy, toasts) | Tasks 1–3 |
| 2. Pass full parameters map from PPS response | Task 1 (payload) + Task 3 Step 3e (extraction) |
| 3. Render Cancel option when PPS returns it | Task 4 (registry-driven; test-only) |
| 4. Confirmation dialog before executing | Task 2 (registry `confirmation`) + Task 3 tests |
| 5. Gate behind TerminalAuth flag | Task 0/Q4 — existing gating suffices, no code |
| Comment: grey on absence of capture action | Task 5 |
| Comment: capturable total keyed on capture action | Task 5 Step 4 |
| Comment: actions-request coverage gaps | Task 6 |
| Comment: Pending label stays status-derived | Task 5 Step 1 (regression test) |
| Comment: confirm grey rule with Cindy | Task 0/Q3 |
