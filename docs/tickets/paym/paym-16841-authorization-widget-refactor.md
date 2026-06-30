# PAYM-16841: Authorization Widget Refactor — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor the authorization widget in mfd-folio so it encapsulates its own data fetching and business logic, removing auth concerns from the parent `ActionsSection` and making future actions (cancel, increment) trivial to add.

**Architecture:** Two-layer (hook + view). A single `useAuthorizationWidgetData` hook internally orchestrates all queries and business logic (totals, status, action mapping, mutations, pending state), returning a fully-prepared data object. A self-contained `<Authorizations />` component renders what the hook gives it, including its own `ActionSectionItem`. An action registry maps action names to config (label, icon, destructive flag) so the dropdown renders dynamically with zero branching. When the future single PPS endpoint arrives, only the hook internals change — the view is untouched.

**Tech Stack:** React 18, TypeScript, React Query (via `useQueryGet`/`useMutation` from mfdCommon), Chakra UI (via mfdCommon/ui-library), Jest + RTL

**Repo:** `mfd-folio` (`repos/mfd-folio/`)  
**Base branch:** `dev`

---

## Background

The authorization widget lives inside `ActionsSection` in the folio right panel. It was grafted into an existing ACC-team pattern (deposits, AR, commission), and the props and logic grew organically across PAYM-15999, PAYM-16579, and PAYM-16745.

**Current data flow:**
```
ActionsSection.tsx (lines 74-89)
  ├── useQueryInventoryCreditCardsList()     → creditCards
  ├── useAuthorizationsFromCreditCards()     → Authorization[]
  ├── compute paymentIds, count, capturableTotal
  ├── useQueryAvailableActions()             → availableActionsMap
  └── passes everything as props ↓

AuthorizationsAccordionContent.tsx (512 lines)
  ├── useMutationCaptureAuthorization()
  ├── useMutationVoidAuthorization()
  ├── pendingIds state, captureTarget state, captureCapturableAmount state
  ├── handleCaptureOpen, handleCaptureSubmit, handleCaptureClose, handleVoid
  ├── toast notifications, confirmation dialogs
  ├── re-computes capturableTotal (duplicated!)
  └── renders AuthorizationRow with 6 props each
        └── ServerDrivenActionsDropdown (branches on action name)
```

**Target data flow:**
```
Authorizations.tsx (self-contained)
  └── useAuthorizationWidgetData(propertyId, sourceId, sourceKind, ...)
        ├── (internal) useQueryInventoryCreditCardsList
        ├── (internal) useAuthorizationsFromCreditCards → join with available actions
        ├── (internal) useQueryAvailableActions
        ├── (internal) useMutationCaptureAuthorization, useMutationVoidAuthorization
        ├── (internal) pending state, capture modal state, confirmations, toasts
        ├── (future: feature-flag switch to single PPS endpoint)
        └── returns: { authorizations, count, capturableTotal, handlers, ... }
```

## Key Files Reference

**Current files (read these first for context):**

| File | Lines | Role |
|------|-------|------|
| `src/models/authorizations/Authorization.ts` | 40 | Types: `Authorization`, `AvailableAction`, `AvailableActionsMap`, `AuthorizationStatus` |
| `src/models/authorizations/useAuthorizationsFromCreditCards.ts` | 55 | Extracts uncaptured auths from credit card logs (legacy 2-query path) |
| `src/models/authorizations/useQueryAvailableActions.ts` | 63 | Fetches available actions from PPS, builds `AvailableActionsMap` |
| `src/models/authorizations/useMutationCaptureAuthorization.ts` | 47 | Capture mutation — hits `/connect/payment/add` with `transaction_type: 'Capture'` |
| `src/models/authorizations/useMutationVoidAuthorization.ts` | 47 | Void mutation — hits `/connect/payment/add` with `transaction_type: 'Void'` |
| `src/features/FolioTab/components/RightPanel/ActionsSection/ActionsSection.tsx` | 238 | Parent component — auth logic on lines 74-89, renders `AuthorizationsAccordionContent` on lines 158-174 |
| `src/features/FolioTab/components/RightPanel/ActionsSection/components/AuthorizationsAccordionContent.tsx` | 512 | All auth view + business logic: rows, dropdowns, mutations, pending state, modal, toasts |
| `src/features/FolioTab/components/RightPanel/ActionsSection/components/CaptureAuthorizationModal.tsx` | 124 | Modal for entering capture amount |
| `src/features/FolioTab/components/RightPanel/ActionsSection/hooks/useActionSectionAvailability.ts` | 85 | Computes `canViewAuthorizations` (and other section flags) |
| `src/features/FolioTab/components/RightPanel/ActionsSection/ActionSectionItem.tsx` | 218 | Generic accordion/clickable row — reused by auth, deposits, AR, commission |

**Test files (read the patterns before writing new tests):**

| File | Role |
|------|------|
| `src/features/FolioTab/components/RightPanel/ActionsSection/components/__tests__/AuthorizationsAccordionContent.test.tsx` | Current tests — uses `@cloudbeds/mfd-common-mocks`, jest.mock for mfdCommon/* |
| `src/models/authorizations/__tests__/useAuthorizationsFromCreditCards.test.ts` | Tests for the extraction hook |
| `src/models/authorizations/__tests__/useQueryAvailableActions.test.ts` | Tests for the available actions query |

---

## File Structure

### New files

| File | Responsibility |
|------|---------------|
| `src/models/authorizations/useAuthorizationWidgetData.ts` | **The core deliverable.** Single hook that orchestrates all auth queries, joins auths with actions, computes derived state (count, capturableTotal), manages mutations/pending/modal state, and returns a prepared `AuthorizationWidgetData` object. |
| `src/models/authorizations/actionRegistry.ts` | Static config mapping action names → `{ label, icon, isDestructive }`. Used by the dropdown for rendering and by the hook for confirmation config. |
| `src/models/authorizations/__tests__/useAuthorizationWidgetData.test.ts` | Tests for the unified hook |

### Modified files

| File | What changes |
|------|-------------|
| `src/models/authorizations/Authorization.ts` | Add `EnrichedAuthorization` type (auth + joined actions + derived flags) |
| `src/models/authorizations/index.ts` | Add exports for new hook and types |
| `src/features/.../components/AuthorizationsAccordionContent.tsx` | **Heavy refactor:** Strip business logic (mutations, pending state, modal state, toasts, confirmations, total calc). Becomes a thin view that receives prepared data from the hook. `AuthorizationRow` props shrink from 6 to 3. `ServerDrivenActionsDropdown` and `AuthorizationActionsDropdown` merge into a single generic dropdown driven by the registry. |
| `src/features/.../ActionsSection.tsx` | Remove lines 74-89 (auth data fetching). Remove the `AuthorizationsAccordionContent` render block. Replace with `<Authorizations />`. |
| `src/features/.../components/index.ts` | Add `Authorizations` export |
| `src/features/.../components/__tests__/AuthorizationsAccordionContent.test.tsx` | Update to match new props/structure |
| `src/features/.../ActionsSection/__tests__/ActionsSection.test.tsx` | Update to remove auth-specific mocking |

### Files that DO NOT change

| File | Why |
|------|-----|
| `useAuthorizationsFromCreditCards.ts` | Still used by the hook internally — same extraction logic |
| `useQueryAvailableActions.ts` | Still used by the hook internally — same query |
| `useMutationCaptureAuthorization.ts` | Still used by the hook internally |
| `useMutationVoidAuthorization.ts` | Still used by the hook internally |
| `CaptureAuthorizationModal.tsx` | Props unchanged — still receives `isOpen`, `authorizedAmount`, `capturableAmount`, `onSubmit`, `onClose` |
| `ActionSectionItem.tsx` | Generic component, unchanged |
| `useActionSectionAvailability.ts` | Permission/FF logic unchanged |

---

## Tasks

### Task 1: Add `EnrichedAuthorization` type to the authorization model

**Files:**
- Modify: `src/models/authorizations/Authorization.ts`

The `EnrichedAuthorization` type is the "unified type" both current and future data paths converge on. It extends `Authorization` with its joined available actions and status-derived display properties.

- [ ] **Step 1: Add `EnrichedAuthorization` type**

Open `src/models/authorizations/Authorization.ts` and add at the bottom, after the existing `AvailableActionsMap` type:

```typescript
export type EnrichedAuthorization = Authorization & {
  availableActions: AvailableAction[];
  is3DSPending: boolean;
  statusLabel: string | undefined;
};
```

- [ ] **Step 2: Commit**

```bash
git add src/models/authorizations/Authorization.ts
git commit -m "refactor(authorizations): add EnrichedAuthorization type

PAYM-16841 — unified type that joins an authorization with its
available actions and status-derived display properties."
```

---

### Task 2: Create the action registry

**Files:**
- Create: `src/models/authorizations/actionRegistry.ts`
- Modify: `src/models/authorizations/index.ts`

The action registry is a static config object that maps PPS action names to their display properties. The dropdown reads from this for rendering; the hook reads from it for confirmation config. Adding a new action (cancel, scheduled capture, increment) means adding one entry here.

- [ ] **Step 1: Create the action registry file**

Create `src/models/authorizations/actionRegistry.ts`:

```typescript
import { lang } from 'mfdCommon/Libs';
import { BanIcon, CheckIcon } from 'mfdCommon/ui-library';
import type { ElementType } from 'react';

export type ActionConfig = {
  label: string;
  successTitle: string;
  icon: ElementType;
  isDestructive: boolean;
  requiresConfirmation: boolean;
  confirmationTitle?: string;
  confirmationMessage?: string;
  confirmButtonLabel?: string;
};

export const ACTION_REGISTRY: Record<string, ActionConfig> = {
  capture: {
    label: lang('reservation/capture_authorization'),
    successTitle: lang('payments/authorization_captured'),
    icon: CheckIcon,
    isDestructive: false,
    requiresConfirmation: false,
  },
  void: {
    label: lang('reservation/void_authorization'),
    successTitle: lang('payments/authorization_voided'),
    icon: BanIcon,
    isDestructive: true,
    requiresConfirmation: true,
    confirmationTitle: lang('confirm'),
    confirmationMessage: lang('payments/void_authorization_confirmation'),
    confirmButtonLabel: lang('yes'),
  },
};
```

- [ ] **Step 2: Add export to index**

In `src/models/authorizations/index.ts`, add:

```typescript
export * from './actionRegistry';
```

- [ ] **Step 3: Commit**

```bash
git add src/models/authorizations/actionRegistry.ts src/models/authorizations/index.ts
git commit -m "refactor(authorizations): add action registry

PAYM-16841 — static config mapping action names to display properties
(label, icon, destructive flag, confirmation config). Adding a new
action means one new entry."
```

---

### Task 3: Create `useAuthorizationWidgetData` hook

**Files:**
- Create: `src/models/authorizations/useAuthorizationWidgetData.ts`
- Modify: `src/models/authorizations/index.ts`

This is the core deliverable — the "method which reads data from BE and makes a list of the unified types" that Vova asked for. It encapsulates all data fetching, business logic, mutations, pending state, and capture modal state.

- [ ] **Step 1: Write the test file**

Create `src/models/authorizations/__tests__/useAuthorizationWidgetData.test.ts`:

```typescript
import {
  mockMfdCommonContracts,
  mockMfdCommonHooks,
  mockMfdCommonLibs,
  mockMfdCommonModels,
} from '@cloudbeds/mfd-common-mocks';

const mockNotify = jest.fn();
const mockShowConfirmDialog = jest.fn();
const mockMutateCaptureAuthorization = jest.fn();
const mockMutateVoidAuthorization = jest.fn();

jest.mock('mfdCommon/Contracts', () => ({
  ...mockMfdCommonContracts,
  usePropertyCurrencyLib: jest.fn(() => ({
    formatCurrency: jest.fn((val: number) => `$${val}`),
  })),
}));

jest.mock('mfdCommon/Hooks', () => ({
  ...mockMfdCommonHooks,
  useFeatureFlag: jest.fn(() => ({
    isEnabled: jest.fn(() => true),
    FeatureFlag: { TerminalAuth: 'TerminalAuth' },
  })),
}));

jest.mock('mfdCommon/Libs', () => ({
  ...mockMfdCommonLibs,
  lang: jest.fn((key: string) => key),
  useConfirmDialog: jest.fn(() => ({
    showConfirmDialog: mockShowConfirmDialog,
  })),
  useQueryGet: jest.fn(() => ({ data: undefined, isLoading: false, isError: false })),
  useMutation: jest.fn(() => ({ mutate: jest.fn(), isLoading: false })),
  useToast: jest.fn(() => ({ notify: mockNotify })),
}));

jest.mock('mfdCommon/Models', () => ({
  ...mockMfdCommonModels,
  API_BASE_ISLAND_URL: 'http://test',
}));

jest.mock('@/models/inventoryCreditCards', () => ({
  useQueryInventoryCreditCardsList: jest.fn(() => ({ data: undefined })),
}));

import { renderHook } from '@testing-library/react';
import { AuthorizationStatus } from '../Authorization';
import { useAuthorizationWidgetData } from '../useAuthorizationWidgetData';

const defaultParams = {
  propertyId: 'prop-1',
  sourceId: 'booking-1',
  sourceKind: 'reservation' as const,
  bookingId: 'booking-1',
  groupProfileId: undefined,
};

describe('useAuthorizationWidgetData', () => {
  it('returns empty state when no credit cards exist', () => {
    const { result } = renderHook(() => useAuthorizationWidgetData(defaultParams));

    expect(result.current.authorizations).toEqual([]);
    expect(result.current.count).toBe(0);
    expect(result.current.capturableTotal).toBe(0);
    expect(result.current.isEmpty).toBe(true);
  });

  it('enriches authorizations with available actions', () => {
    const { useQueryInventoryCreditCardsList } = jest.requireMock('@/models/inventoryCreditCards');
    useQueryInventoryCreditCardsList.mockReturnValue({
      data: [
        {
          id: 'card-1',
          cardType: 'visa',
          cardNumber: '4242',
          cardholderName: 'Test',
          createdAt: '2026-01-01',
          logs: {
            logs: [
              {
                transaction_type: 'Authorize',
                payment_id: 'pay-1',
                price: '100.00',
                payment_status: 'active',
                captured_value: '0',
                refunded_value: '0',
              },
            ],
          },
        },
      ],
    });

    const { result } = renderHook(() => useAuthorizationWidgetData(defaultParams));

    expect(result.current.authorizations).toHaveLength(1);
    expect(result.current.authorizations[0].paymentId).toBe('pay-1');
    expect(result.current.authorizations[0].is3DSPending).toBe(false);
    expect(result.current.authorizations[0].availableActions).toEqual([]);
    expect(result.current.count).toBe(1);
    expect(result.current.capturableTotal).toBe(100);
    expect(result.current.isEmpty).toBe(false);
  });

  it('excludes pending authorizations from capturable total', () => {
    const { useQueryInventoryCreditCardsList } = jest.requireMock('@/models/inventoryCreditCards');
    useQueryInventoryCreditCardsList.mockReturnValue({
      data: [
        {
          id: 'card-1',
          cardType: 'visa',
          cardNumber: '4242',
          cardholderName: 'Test',
          createdAt: '2026-01-01',
          logs: {
            logs: [
              {
                transaction_type: 'Authorize',
                payment_id: 'pay-1',
                price: '100.00',
                payment_status: 'active',
                captured_value: '0',
                refunded_value: '0',
              },
              {
                transaction_type: 'Authorize',
                payment_id: 'pay-2',
                price: '50.00',
                payment_status: 'pending',
                captured_value: '0',
                refunded_value: '0',
              },
            ],
          },
        },
      ],
    });

    const { result } = renderHook(() => useAuthorizationWidgetData(defaultParams));

    expect(result.current.count).toBe(2);
    expect(result.current.capturableTotal).toBe(100);
    expect(result.current.authorizations[1].is3DSPending).toBe(true);
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd repos/mfd-folio && npx jest src/models/authorizations/__tests__/useAuthorizationWidgetData.test.ts --no-coverage 2>&1 | head -30
```

Expected: FAIL — `useAuthorizationWidgetData` does not exist yet.

- [ ] **Step 3: Create the hook**

Create `src/models/authorizations/useAuthorizationWidgetData.ts`:

```typescript
import { usePropertyCurrencyLib } from 'mfdCommon/Contracts';
import { useFeatureFlag } from 'mfdCommon/Hooks';
import { lang, useConfirmDialog, useToast } from 'mfdCommon/Libs';
import { useCallback, useMemo, useState } from 'react';

import { useQueryInventoryCreditCardsList } from '@/models/inventoryCreditCards';

import {
  type Authorization,
  AuthorizationStatus,
  type AvailableAction,
  type AvailableActionsMap,
  type EnrichedAuthorization,
} from './Authorization';
import { ACTION_REGISTRY } from './actionRegistry';
import { useAuthorizationsFromCreditCards } from './useAuthorizationsFromCreditCards';
import { useMutationCaptureAuthorization } from './useMutationCaptureAuthorization';
import { useMutationVoidAuthorization } from './useMutationVoidAuthorization';
import { useQueryAvailableActions } from './useQueryAvailableActions';

const statusLabels: Partial<Record<AuthorizationStatus, string>> = {
  [AuthorizationStatus.Pending]: lang('payments/pending'),
};

const DEFAULT_ACTIONS: AvailableAction[] = [
  { action: 'capture', parameters: {} },
  { action: 'void', parameters: {} },
];

function enrichAuthorizations(
  authorizations: Authorization[],
  actionsMap: AvailableActionsMap | undefined,
  isTerminalAuthEnabled: boolean,
): EnrichedAuthorization[] {
  return authorizations.map(authorization => {
    const is3DSPending = authorization.status === AuthorizationStatus.Pending;
    let availableActions: AvailableAction[];

    if (!isTerminalAuthEnabled) {
      availableActions = is3DSPending ? [] : DEFAULT_ACTIONS;
    } else {
      availableActions = actionsMap?.get(authorization.paymentId) ?? [];
    }

    return {
      ...authorization,
      availableActions,
      is3DSPending,
      statusLabel: statusLabels[authorization.status],
    };
  });
}

export type AuthorizationWidgetData = {
  authorizations: EnrichedAuthorization[];
  count: number;
  capturableTotal: number;
  isEmpty: boolean;
  isLoading: boolean;
  isActionsLoading: boolean;

  pendingIds: Set<string>;

  captureTarget: EnrichedAuthorization | null;
  captureCapturableAmount: number | undefined;
  isCaptureLoading: boolean;

  handleAction: (actionName: string, authorization: EnrichedAuthorization) => void;
  handleCaptureSubmit: (amount: number) => void;
  handleCaptureClose: () => void;

  formatCurrency: (amount: number) => string;
};

type UseAuthorizationWidgetDataParams = {
  propertyId: string;
  sourceId: string;
  sourceKind: string;
  bookingId: string | undefined;
  groupProfileId: string | undefined;
};

export function useAuthorizationWidgetData({
  propertyId,
  sourceId,
  sourceKind,
  bookingId,
  groupProfileId,
}: UseAuthorizationWidgetDataParams): AuthorizationWidgetData {
  const { formatCurrency } = usePropertyCurrencyLib();
  const { notify } = useToast();
  const { showConfirmDialog } = useConfirmDialog();
  const { isEnabled, FeatureFlag } = useFeatureFlag();
  const isTerminalAuthEnabled = isEnabled(FeatureFlag.TerminalAuth);

  const { data: creditCards } = useQueryInventoryCreditCardsList({
    propertyId,
    bookingId,
    groupProfileId,
    houseAccountId: undefined,
  });

  const rawAuthorizations = useAuthorizationsFromCreditCards(creditCards);

  const paymentIds = useMemo(
    () => rawAuthorizations.map(authorization => authorization.paymentId).filter(Boolean),
    [rawAuthorizations],
  );

  const { availableActionsMap, isLoading: isActionsLoading } = useQueryAvailableActions({
    paymentIds,
    propertyId,
  });

  const authorizations = useMemo(
    () => enrichAuthorizations(rawAuthorizations, availableActionsMap, isTerminalAuthEnabled),
    [rawAuthorizations, availableActionsMap, isTerminalAuthEnabled],
  );

  const count = authorizations.length;
  const capturableTotal = useMemo(
    () =>
      authorizations
        .filter(authorization => !authorization.is3DSPending)
        .reduce((sum, authorization) => sum + authorization.amount, 0),
    [authorizations],
  );

  const { mutate: captureAuthorization, isLoading: isCaptureLoading } = useMutationCaptureAuthorization();
  const { mutate: voidAuthorization } = useMutationVoidAuthorization();

  const [pendingIds, setPendingIds] = useState<Set<string>>(new Set());
  const [captureTarget, setCaptureTarget] = useState<EnrichedAuthorization | null>(null);
  const [captureCapturableAmount, setCaptureCapturableAmount] = useState<number | undefined>(undefined);

  const addPending = useCallback((id: string) => {
    setPendingIds(prev => new Set(prev).add(id));
  }, []);

  const removePending = useCallback((id: string) => {
    setPendingIds(prev => {
      const next = new Set(prev);
      next.delete(id);
      return next;
    });
  }, []);

  const executeCapture = useCallback(
    (authorization: EnrichedAuthorization, capturableAmount?: number) => {
      setCaptureTarget(authorization);
      setCaptureCapturableAmount(capturableAmount);
    },
    [],
  );

  const executeVoid = useCallback(
    async (authorization: EnrichedAuthorization) => {
      const config = ACTION_REGISTRY.void;
      if (config.requiresConfirmation) {
        const isConfirmed = await showConfirmDialog({
          title: config.confirmationTitle ?? '',
          message: config.confirmationMessage ?? '',
          confirmButtonLabel: config.confirmButtonLabel,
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
          bookingId: sourceId,
        },
        {
          onSuccess: () => {
            removePending(authorization.authorizationId);
            notify({ status: 'success', title: config.successTitle });
          },
          onError: () => {
            removePending(authorization.authorizationId);
            notify({ status: 'error', title: lang('error'), description: lang('an_error_has_occurred') });
          },
        },
      );
    },
    [voidAuthorization, propertyId, sourceId, notify, showConfirmDialog, addPending, removePending],
  );

  const handleAction = useCallback(
    (actionName: string, authorization: EnrichedAuthorization) => {
      if (actionName === 'capture') {
        const capturableAmount = authorization.availableActions
          .find(action => action.action === 'capture')
          ?.parameters.capturable_amount;
        executeCapture(authorization, capturableAmount ? parseFloat(capturableAmount) : undefined);
      } else if (actionName === 'void') {
        executeVoid(authorization);
      }
    },
    [executeCapture, executeVoid],
  );

  const handleCaptureSubmit = useCallback(
    (amount: number) => {
      if (!captureTarget) return;

      const config = ACTION_REGISTRY.capture;
      addPending(captureTarget.authorizationId);
      setCaptureTarget(null);
      captureAuthorization(
        {
          cardId: captureTarget.cardId,
          amount,
          propertyId,
          paymentId: captureTarget.paymentId,
          bookingId: sourceId,
        },
        {
          onSuccess: () => {
            removePending(captureTarget.authorizationId);
            notify({ status: 'success', title: config.successTitle });
          },
          onError: () => {
            removePending(captureTarget.authorizationId);
            notify({ status: 'error', title: lang('error'), description: lang('an_error_has_occurred') });
          },
        },
      );
    },
    [captureTarget, captureAuthorization, propertyId, sourceId, notify, addPending, removePending],
  );

  const handleCaptureClose = useCallback(() => {
    setCaptureTarget(null);
    setCaptureCapturableAmount(undefined);
  }, []);

  return {
    authorizations,
    count,
    capturableTotal,
    isEmpty: count === 0,
    isLoading: false,
    isActionsLoading,
    pendingIds,
    captureTarget,
    captureCapturableAmount,
    isCaptureLoading,
    handleAction,
    handleCaptureSubmit,
    handleCaptureClose,
    formatCurrency,
  };
}
```

> **Note:** The `lang()` calls inside `executeVoid` and `handleCaptureSubmit` need an import. Add `lang` to the `mfdCommon/Libs` import: `import { lang, useConfirmDialog, useToast } from 'mfdCommon/Libs';`. The error keys are `lang('error')` and `lang('an_error_has_occurred')` — matching the existing translations object at `src/features/FolioTab/components/RightPanel/models/translations.ts:67-68`. Since this hook lives in `src/models/` (not the feature directory), calling `lang()` directly is the right pattern.

- [ ] **Step 4: Add export to index**

In `src/models/authorizations/index.ts`, add:

```typescript
export * from './useAuthorizationWidgetData';
```

- [ ] **Step 5: Run the tests**

```bash
cd repos/mfd-folio && npx jest src/models/authorizations/__tests__/useAuthorizationWidgetData.test.ts --no-coverage 2>&1 | tail -20
```

Expected: 3 tests pass. Fix any mock issues — the mocking pattern should match `useQueryAvailableActions.test.ts`.

- [ ] **Step 6: Commit**

```bash
git add src/models/authorizations/useAuthorizationWidgetData.ts src/models/authorizations/__tests__/useAuthorizationWidgetData.test.ts src/models/authorizations/index.ts
git commit -m "refactor(authorizations): add useAuthorizationWidgetData hook

PAYM-16841 — single hook that orchestrates all auth queries, joins
authorizations with available actions, computes derived state, and
manages mutations/pending/modal state. The view receives prepared data."
```

---

### Task 4: Refactor `AuthorizationsAccordionContent` into a thin view

**Files:**
- Modify: `src/features/FolioTab/components/RightPanel/ActionsSection/components/AuthorizationsAccordionContent.tsx`

Strip all business logic out of this component. It becomes a thin view that receives `AuthorizationWidgetData` and renders what it's given. The mutations, pending state, modal state, toasts, confirmations, and total calculation all move to the hook (Task 3).

- [ ] **Step 1: Define the new props type**

Replace the `AuthorizationsAccordionContentProps` type at line 39-44 with:

```typescript
import type { AuthorizationWidgetData } from '@/models';

export type AuthorizationsAccordionContentProps = Pick<
  AuthorizationWidgetData,
  | 'authorizations'
  | 'capturableTotal'
  | 'isActionsLoading'
  | 'pendingIds'
  | 'captureTarget'
  | 'captureCapturableAmount'
  | 'isCaptureLoading'
  | 'handleAction'
  | 'handleCaptureSubmit'
  | 'handleCaptureClose'
  | 'formatCurrency'
>;
```

- [ ] **Step 2: Simplify `AuthorizationRow` props**

Replace the `AuthorizationRowProps` type (line 50-57) with:

```typescript
type AuthorizationRowProps = {
  authorization: EnrichedAuthorization;
  isPending: boolean;
  onAction: (actionName: string, authorization: EnrichedAuthorization) => void;
  isActionsLoading: boolean;
};
```

4 meaningful props instead of 6. `isActionsLoading` is still needed to show a spinner while PPS actions are loading (when the TerminalAuth flag is on but data hasn't arrived yet).

- [ ] **Step 3: Update `AuthorizationRow` to use enriched model**

The row now reads display state from the authorization model itself:

```typescript
function AuthorizationRow({
  authorization,
  isPending,
  onAction,
  isActionsLoading,
}: AuthorizationRowProps) {
  const { formatCurrency } = usePropertyCurrencyLib();
  const PaymentIcon = authorization.cardBrand ? iconComponents[authorization.cardBrand as PaymentCardCode] : undefined;

  return (
    <Flex
      justify="space-between"
      align="center"
      gap={2}
      position="relative"
      opacity={authorization.is3DSPending ? 0.5 : 1}
      bg={authorization.is3DSPending ? 'fog.50' : undefined}
      mx={authorization.is3DSPending ? -2 : 0}
      px={authorization.is3DSPending ? 2 : 0}
      py={authorization.is3DSPending ? 1 : 0}
      borderRadius={authorization.is3DSPending ? 'md' : undefined}
    >
      {isPending && (
        <Flex position="absolute" inset={0} align="center" justify="center" zIndex={1}>
          <Spinner size="sm" />
        </Flex>
      )}
      <Flex align="center" gap={2} minW={0} flex={1} opacity={isPending ? 0.4 : 1}>
        {PaymentIcon && <PaymentIcon />}
        <Flex direction="column" minW={0}>
          <TextSpan fontSize="md" fontWeight="semibold" color={authorization.is3DSPending ? 'fog.400' : undefined}>
            *{authorization.cardLast4}
          </TextSpan>
          {authorization.cardholderName && (
            <TextSpan fontSize="md" color={authorization.is3DSPending ? 'fog.400' : 'fog.600'} noOfLines={1}>
              {authorization.cardholderName}
            </TextSpan>
          )}
        </Flex>
      </Flex>
      <Flex align="center" gap={1} flexShrink={0} opacity={isPending ? 0.4 : 1} pointerEvents={isPending ? 'none' : 'auto'}>
        <Flex direction="column" align="flex-end">
          <TextSpan fontSize="md" fontWeight="semibold" whiteSpace="nowrap" color={authorization.is3DSPending ? 'fog.400' : undefined}>
            {formatCurrency(authorization.amount)}
          </TextSpan>
          {authorization.statusLabel && (
            <TextSpan fontSize="sm" color="fog.400">
              {authorization.statusLabel}
            </TextSpan>
          )}
        </Flex>
        {authorization.is3DSPending ? (
          <Box w="32px" />
        ) : authorization.availableActions.length > 0 ? (
          <AuthorizationActionsDropdown
            authorization={authorization}
            onAction={onAction}
          />
        ) : isActionsLoading ? (
          <Box w="32px"><Spinner size="xs" /></Box>
        ) : (
          <Box w="32px" />
        )}
      </Flex>
    </Flex>
  );
}
```

- [ ] **Step 4: Merge the two dropdowns into one registry-driven dropdown**

Replace both `AuthorizationActionsDropdown` and `ServerDrivenActionsDropdown` with a single component:

```typescript
type AuthorizationActionsDropdownProps = {
  authorization: EnrichedAuthorization;
  onAction: (actionName: string, authorization: EnrichedAuthorization) => void;
};

function AuthorizationActionsDropdown({ authorization, onAction }: AuthorizationActionsDropdownProps) {
  return (
    <Menu isLazy placement="bottom-end" strategy="fixed">
      <MenuButton
        as={IconButton}
        aria-label="Authorization actions"
        icon={<ActionsIcon />}
        variant="plain"
        size="sm"
      />
      <MenuList minW="220px">
        {authorization.availableActions.map(availableAction => {
          const config = ACTION_REGISTRY[availableAction.action];
          const Icon = config?.icon;
          const label = config?.label ?? availableAction.action;
          const isDestructive = config?.isDestructive ?? false;

          return (
            <MenuItem
              key={availableAction.action}
              onClick={() => onAction(availableAction.action, authorization)}
              color={isDestructive ? '#e26067' : undefined}
            >
              {Icon && <Icon mr={2} />}
              {label}
            </MenuItem>
          );
        })}
      </MenuList>
    </Menu>
  );
}
```

Add `import { ACTION_REGISTRY } from '@/models';` to the imports.

- [ ] **Step 5: Simplify `AuthorizationsAccordionContent` main component**

Replace the main component body (lines 292-512) with:

```typescript
export function AuthorizationsAccordionContent({
  authorizations,
  capturableTotal,
  isActionsLoading,
  pendingIds,
  captureTarget,
  captureCapturableAmount,
  isCaptureLoading,
  handleAction,
  handleCaptureSubmit,
  handleCaptureClose,
  formatCurrency,
}: AuthorizationsAccordionContentProps) {
  if (authorizations.length === 0) {
    return (
      <Text color="fog.600" mb={0}>
        {translations.noAuthorizationsFound}
      </Text>
    );
  }

  return (
    <>
      <VStack align="stretch" gap={0} spacing={0}>
        <VStack align="stretch" gap={2} divider={<Divider borderColor="fog.200" />}>
          {authorizations.map(authorization => (
            <AuthorizationRow
              key={authorization.authorizationId}
              authorization={authorization}
              isPending={pendingIds.has(authorization.authorizationId)}
              onAction={handleAction}
              isActionsLoading={isActionsLoading}
            />
          ))}
        </VStack>
        <Flex
          justify="space-between"
          align="center"
          bg="fog.100"
          mx={-4}
          mb={-2}
          mt={2}
          px={4}
          py={2}
          borderRadius="md"
        >
          <TextSpan fontSize="md" fontWeight="semibold">
            {translations.totalCapturable}:
          </TextSpan>
          <TextSpan fontSize="md" fontWeight="semibold">
            {formatCurrency(capturableTotal)}
          </TextSpan>
        </Flex>
      </VStack>
      {captureTarget && (
        <CaptureAuthorizationModal
          isOpen={!!captureTarget}
          isLoading={isCaptureLoading}
          authorizedAmount={captureTarget.amount}
          capturableAmount={captureCapturableAmount}
          onSubmit={handleCaptureSubmit}
          onClose={handleCaptureClose}
        />
      )}
    </>
  );
}
```

- [ ] **Step 6: Remove unused imports**

Remove from the imports at the top of the file:
- `useCallback`, `useState` — no longer needed
- `useToast` — moved to hook
- `useConfirmDialog` — moved to hook
- `useMutationCaptureAuthorization` — moved to hook
- `useMutationVoidAuthorization` — moved to hook
- `AuthorizationStatus` — replaced by `is3DSPending` on enriched type
- `AvailableActionsMap` — no longer a prop
- `Skeleton`, `Spinner` (check — `Spinner` is still used in `AuthorizationRow` for pending overlay)

Add to imports:
- `import { ACTION_REGISTRY, type EnrichedAuthorization } from '@/models';`

Keep: `useFolioSourceIdentityContext` import can also be removed since the component no longer calls it — formatCurrency now comes via props. But `usePropertyCurrencyLib` is still used in `AuthorizationRow`. Check if you should pass `formatCurrency` to `AuthorizationRow` via props or let it call the hook directly. Since `AuthorizationRow` is an internal component in the same file, calling the hook directly is fine.

- [ ] **Step 7: Run lint**

```bash
cd repos/mfd-folio && npm run lint 2>&1 | tail -20
cd repos/mfd-folio && npm run lint:ts 2>&1 | tail -20
```

Fix any errors.

- [ ] **Step 8: Commit**

```bash
git add src/features/FolioTab/components/RightPanel/ActionsSection/components/AuthorizationsAccordionContent.tsx
git commit -m "refactor(authorizations): strip business logic from view

PAYM-16841 — AuthorizationsAccordionContent becomes a thin view.
Mutations, pending state, modal state, toasts, confirmations, and
total calculation now live in useAuthorizationWidgetData. AuthorizationRow
props shrink from 6 to 3. Two separate dropdown components merge into
one registry-driven dropdown."
```

---

### Task 5: Create the self-contained `<Authorizations />` component

**Files:**
- Create: `src/features/FolioTab/components/RightPanel/ActionsSection/components/Authorizations.tsx`
- Modify: `src/features/FolioTab/components/RightPanel/ActionsSection/components/index.ts`

This component is the public interface of the authorization widget. It uses the hook, checks visibility, and renders its own `ActionSectionItem`.

- [ ] **Step 1: Create the component**

Create `src/features/FolioTab/components/RightPanel/ActionsSection/components/Authorizations.tsx`:

```typescript
import { SourceKind, type GroupProfile } from 'mfdCommon/Models';
import { LockIcon } from 'mfdCommon/ui-library';

import { useAuthorizationWidgetData } from '@/models';

import { useFolioSourceIdentityContext } from '../../../../context';
import { translations } from '../../models';
import { ActionSectionItem } from '../ActionSectionItem';

import { AuthorizationsAccordionContent } from './AuthorizationsAccordionContent';

export function Authorizations() {
  const { propertyId, source, sourceKind, sourceId } = useFolioSourceIdentityContext();
  const isGroupProfile = sourceKind === SourceKind.GroupProfile;
  const isReservation = sourceKind === SourceKind.Reservation;
  const profileId = isGroupProfile ? (source as GroupProfile)?.profileId || undefined : undefined;

  const widgetData = useAuthorizationWidgetData({
    propertyId,
    sourceId,
    sourceKind,
    bookingId: isReservation ? sourceId : undefined,
    groupProfileId: profileId,
  });

  if (widgetData.isEmpty) return null;

  return (
    <ActionSectionItem
      icon={LockIcon}
      label={translations.authorizations}
      count={widgetData.count}
      formattedAmount={widgetData.formatCurrency(widgetData.capturableTotal)}
      hideAmountWhenExpanded
      isAccordion
      accordionContent={
        <AuthorizationsAccordionContent
          authorizations={widgetData.authorizations}
          capturableTotal={widgetData.capturableTotal}
          isActionsLoading={widgetData.isActionsLoading}
          pendingIds={widgetData.pendingIds}
          captureTarget={widgetData.captureTarget}
          captureCapturableAmount={widgetData.captureCapturableAmount}
          isCaptureLoading={widgetData.isCaptureLoading}
          handleAction={widgetData.handleAction}
          handleCaptureSubmit={widgetData.handleCaptureSubmit}
          handleCaptureClose={widgetData.handleCaptureClose}
          formatCurrency={widgetData.formatCurrency}
        />
      }
    />
  );
}
```

- [ ] **Step 2: Add export**

In `src/features/FolioTab/components/RightPanel/ActionsSection/components/index.ts`, add:

```typescript
export * from './Authorizations';
```

- [ ] **Step 3: Commit**

```bash
git add src/features/FolioTab/components/RightPanel/ActionsSection/components/Authorizations.tsx src/features/FolioTab/components/RightPanel/ActionsSection/components/index.ts
git commit -m "refactor(authorizations): add self-contained Authorizations component

PAYM-16841 — self-contained component that uses useAuthorizationWidgetData
and renders its own ActionSectionItem. ActionsSection will delegate to
this instead of owning auth logic."
```

---

### Task 6: Remove authorization logic from `ActionsSection`

**Files:**
- Modify: `src/features/FolioTab/components/RightPanel/ActionsSection/ActionsSection.tsx`

Replace the authorization data fetching (lines 74-89) and rendering (lines 158-174) with a single `<Authorizations />` component.

- [ ] **Step 1: Update imports**

Remove these imports (no longer needed in ActionsSection):
- `AuthorizationStatus` from `@/models`
- `useAuthorizationsFromCreditCards` from `@/models`
- `useQueryAvailableActions` from `@/models`
- `useMemo` from `react` (check — may still be needed for `arLedgers`)

Change the import from `./components`:
- Remove `AuthorizationsAccordionContent` from the destructured import
- Add `Authorizations` to the destructured import

The `useQueryInventoryCreditCardsList` import stays — it's still used for the saved cards count on line 153.

- [ ] **Step 2: Remove authorization data logic**

Delete lines 74-89 of `ActionsSection.tsx`:

```typescript
// DELETE all of this:
  const authorizations = useAuthorizationsFromCreditCards(creditCards);
  const authorizationsCount = authorizations.length;
  const authorizationsCapturableTotal = authorizations
    .filter(authorization => authorization.status !== AuthorizationStatus.Pending)
    .reduce((sum, authorization) => sum + authorization.amount, 0);

  const paymentIds = useMemo(
    () => authorizations.map(authorization => authorization.paymentId).filter(Boolean),
    [
      authorizations,
    ],
  );
  const { availableActionsMap, isLoading: isActionsLoading } = useQueryAvailableActions({
    paymentIds,
    propertyId,
  });
```

- [ ] **Step 3: Replace the authorization render block**

Replace lines 158-175 (the `canViewAuthorizations && authorizationsCount > 0` block):

```typescript
// BEFORE:
      {canViewAuthorizations && authorizationsCount > 0 ? (
        <ActionSectionItem
          icon={LockIcon}
          label={translations.authorizations}
          count={authorizationsCount}
          formattedAmount={formatCurrency(authorizationsCapturableTotal)}
          hideAmountWhenExpanded
          isAccordion
          accordionContent={
            <AuthorizationsAccordionContent
              authorizations={authorizations}
              isLoading={false}
              availableActionsMap={availableActionsMap}
              isActionsLoading={isActionsLoading}
            />
          }
        />
      ) : null}

// AFTER:
      {canViewAuthorizations ? <Authorizations /> : null}
```

Note the visibility check simplifies: `authorizationsCount > 0` is now handled internally by the `Authorizations` component (it returns `null` when empty).

- [ ] **Step 4: Remove unused imports**

After the deletions, remove these imports that are no longer referenced:
- `LockIcon` — only used on line 160 (the auth `ActionSectionItem`), which is now removed. Delete from the `mfdCommon/ui-library` import.
- `AuthorizationStatus` — was used for the capturable total filter. Delete from the `@/models` import.
- `useAuthorizationsFromCreditCards` — was called on line 74. Delete from the `@/models` import.
- `useQueryAvailableActions` — was called on line 86. Delete from the `@/models` import.

Keep these — they're still used:
- `useMemo` — still used for `arLedgers` on line 126.
- `usePropertyCurrencyLib` / `formatCurrency` — still used for deposits on line 132.
- `useQueryInventoryCreditCardsList` — still used for saved cards count on line 67/153.

- [ ] **Step 5: Run lint and type check**

```bash
cd repos/mfd-folio && npm run lint 2>&1 | tail -20
cd repos/mfd-folio && npm run lint:ts 2>&1 | tail -20
```

- [ ] **Step 6: Commit**

```bash
git add src/features/FolioTab/components/RightPanel/ActionsSection/ActionsSection.tsx
git commit -m "refactor(authorizations): remove auth logic from ActionsSection

PAYM-16841 — ActionsSection no longer owns authorization data fetching,
extraction, or available actions loading. Renders <Authorizations />
which is fully self-contained."
```

---

### Task 7: Update tests

**Files:**
- Modify: `src/features/FolioTab/components/RightPanel/ActionsSection/components/__tests__/AuthorizationsAccordionContent.test.tsx`
- Modify: `src/features/FolioTab/components/RightPanel/ActionsSection/__tests__/ActionsSection.test.tsx`

- [ ] **Step 1: Read the existing test files**

Read both test files fully to understand the mocking patterns, test structure, and which behaviors are currently covered.

- [ ] **Step 2: Update `AuthorizationsAccordionContent.test.tsx`**

The component's props changed significantly. Update:
- Remove mocks for `useMutationCaptureAuthorization`, `useMutationVoidAuthorization`, `useConfirmDialog` — these are now in the hook
- Change prop setup: instead of `authorizations`, `availableActionsMap`, `isActionsLoading`, the component now receives the `AuthorizationWidgetData` shape (see Task 4 Step 1 for the new props type)
- The test should verify rendering behavior, not mutation/business logic (that's tested in `useAuthorizationWidgetData.test.ts`)
- Keep tests for: authorization rows render, pending state styling, capture modal opening, dropdown actions rendering

- [ ] **Step 3: Update `ActionsSection.test.tsx`**

- Remove mocks for `useAuthorizationsFromCreditCards`, `useQueryAvailableActions`
- Mock the `Authorizations` component instead: `jest.mock('../components/Authorizations', () => ({ Authorizations: () => <div data-testid="authorizations" /> }))`
- Simplify auth-related assertions to just check that `Authorizations` renders when `canViewAuthorizations` is true

- [ ] **Step 4: Run all auth-related tests**

```bash
cd repos/mfd-folio && npx jest --testPathPattern="(Authorization|ActionsSection)" --no-coverage 2>&1 | tail -30
```

Fix any failures.

- [ ] **Step 5: Run the full test suite**

```bash
cd repos/mfd-folio && npm test -- --no-coverage 2>&1 | tail -30
```

Ensure no regressions.

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "test(authorizations): update tests for refactored widget

PAYM-16841 — AuthorizationsAccordionContent tests now verify rendering
with the new props shape. ActionsSection tests mock the self-contained
Authorizations component. Hook tests cover business logic."
```

---

### Task 8: Run lint, type check, and full test suite

**Files:** None (validation only)

- [ ] **Step 1: Lint**

```bash
cd repos/mfd-folio && npm run lint
```

- [ ] **Step 2: Type check**

```bash
cd repos/mfd-folio && npm run lint:ts
```

- [ ] **Step 3: Full test suite**

```bash
cd repos/mfd-folio && npm test -- --no-coverage
```

- [ ] **Step 4: Fix any issues and commit**

If any issues, fix them and commit with:
```bash
git commit -m "fix(authorizations): address lint/type/test issues from refactor"
```

---

## Design Decisions & Rationale

### Why 2 layers, not 3?
React Query IS the repository layer. TypeScript's structural typing eliminates the need for formal DTOs. A single hook that fetches and transforms is idiomatic React. (Agreed in DM thread on 2026-06-19.)

### Why the hook owns mutations and pending state?
The ticket says "too much business logic in the view." Mutations, pending state, modal state, confirmations, and toasts are all business logic. Moving them to the hook makes the view truly dumb — it renders what it's given.

### Why an action registry?
The ticket identifies that `handleAction` "branches on `if action === 'capture' ... else if action === 'void'`" — not truly generic. The registry pattern means adding cancel is one config entry, not new props/handlers/branches. The registry is static config (labels, icons, destructive flags); the dynamic parts (mutation functions) are closures in the hook.

### Why `Authorizations` renders its own `ActionSectionItem`?
Vova explicitly proposed this: replace the auth block in ActionsSection with `<Authorizations inventoryObject={...} />`. It encapsulates the widget's rendering concern. React Query deduplicates the credit cards query (shared with saved cards).

### Future migration path
When the new single PPS endpoint replaces the current 2-query+join approach:
1. Add a feature flag check inside `useAuthorizationWidgetData`
2. Legacy path: `useAuthorizationsFromCreditCards` + `useQueryAvailableActions` (existing)
3. New path: single query hook (new)
4. Both paths produce `EnrichedAuthorization[]` — the hook's return type doesn't change
5. The view is untouched
6. Cleanup = delete the legacy path + feature flag check

---

## What This PR Does NOT Do

- Does not change `CaptureAuthorizationModal` — its props are unchanged
- Does not change `ActionSectionItem` — generic component, unaffected
- Does not change `useActionSectionAvailability` — permission/FF logic unchanged
- Does not change the mutation hooks — still used internally by the new hook
- Does not change `useAuthorizationsFromCreditCards` — still used internally
- Does not change `useQueryAvailableActions` — still used internally
- Does not add CODEOWNERS changes — discussed in DM but explicitly deferred
- Does not implement the future single-endpoint path — just structures the code so it's a clean addition later
