# PAYM-16841 Implementation Prompts

Run these in order. Each prompt is self-contained — paste it into a Claude Code session working in the `repos/mfd-folio` directory.

---

## Prompt 1: Create branch + foundation types + action registry

**Effort:** `/effort medium`

```
Read the implementation plan at /Users/andrew.faulkner/projects/cloudbeds/docs/superpowers/plans/2026-06-26-paym-16841-authorization-widget-refactor.md

This is a refactoring ticket for the authorization widget in mfd-folio. We're starting implementation now.

First, create a feature branch from dev:

  git fetch origin dev
  git checkout -b feat/PAYM-16841-refactor-auth-widget origin/dev

Then implement Tasks 1 and 2 from the plan:

**Task 1:** Add the `EnrichedAuthorization` type to `src/models/authorizations/Authorization.ts`. This extends `Authorization` with `availableActions`, `is3DSPending`, and `statusLabel`.

**Task 2:** Create the action registry at `src/models/authorizations/actionRegistry.ts`. This maps action names ("capture", "void") to their static display config: label, successTitle, icon, isDestructive, confirmation config. Add the export to `src/models/authorizations/index.ts`.

Follow the plan exactly for the type definitions and registry shape. Commit each task separately with the commit messages from the plan. Run lint after: `npm run lint && npm run lint:ts`
```

---

## Prompt 2: Create `useAuthorizationWidgetData` hook

**Effort:** `/effort high`

```
Read the implementation plan at /Users/andrew.faulkner/projects/cloudbeds/docs/superpowers/plans/2026-06-26-paym-16841-authorization-widget-refactor.md

You're on the `feat/PAYM-16841-refactor-auth-widget` branch in mfd-folio. Tasks 1-2 are done (EnrichedAuthorization type and action registry exist).

Implement Task 3: Create the `useAuthorizationWidgetData` hook.

Create `src/models/authorizations/useAuthorizationWidgetData.ts` — this is the core deliverable. The hook:

1. Takes `{ propertyId, sourceId, sourceKind, bookingId, groupProfileId }`
2. Internally calls `useQueryInventoryCreditCardsList`, `useAuthorizationsFromCreditCards`, `useQueryAvailableActions`
3. Checks the `FeatureFlag.TerminalAuth` flag — when OFF, each non-pending auth gets default [capture, void] actions; when ON, uses PPS-provided actions
4. Joins authorizations with their available actions via `enrichAuthorizations()` to produce `EnrichedAuthorization[]`
5. Computes count, capturableTotal (excluding 3DS pending), isEmpty
6. Owns mutation hooks (`useMutationCaptureAuthorization`, `useMutationVoidAuthorization`)
7. Manages pending state (Set of IDs), capture modal state, confirmation dialogs, toast notifications
8. Returns `AuthorizationWidgetData` with all prepared data + handlers

Also create the test file `src/models/authorizations/__tests__/useAuthorizationWidgetData.test.ts` with at least these cases:
- Returns empty state when no credit cards
- Enriches authorizations with available actions
- Excludes pending authorizations from capturable total

Follow the plan for the exact implementation. Use the correct translation keys:
- Success: `lang('payments/authorization_captured')`, `lang('payments/authorization_voided')`
- Error: `lang('error')`, `lang('an_error_has_occurred')`
- Confirmation: `lang('confirm')`, `lang('payments/void_authorization_confirmation')`, `lang('yes')`

Add the export to `src/models/authorizations/index.ts`. Run the tests, lint, and type check. Commit with the message from the plan.
```

---

## Prompt 3: Refactor `AuthorizationsAccordionContent` into a thin view

**Effort:** `/effort high`

```
Read the implementation plan at /Users/andrew.faulkner/projects/cloudbeds/docs/superpowers/plans/2026-06-26-paym-16841-authorization-widget-refactor.md

You're on the `feat/PAYM-16841-refactor-auth-widget` branch in mfd-folio. Tasks 1-3 are done (types, registry, and hook exist).

Implement Task 4: Refactor `AuthorizationsAccordionContent.tsx` from 512 lines of mixed logic into a thin view.

Changes to `src/features/FolioTab/components/RightPanel/ActionsSection/components/AuthorizationsAccordionContent.tsx`:

1. **New props type:** Replace the old `AuthorizationsAccordionContentProps` with one that uses `Pick<AuthorizationWidgetData, ...>` to receive prepared data from the hook. Add `isActionsLoading` to the picked fields.

2. **Simplify AuthorizationRow:** Props shrink from 6 to 4: `authorization: EnrichedAuthorization`, `isPending`, `onAction`, `isActionsLoading`. The row reads `is3DSPending`, `statusLabel`, and `availableActions` directly from the enriched authorization model.

3. **Merge the two dropdowns:** Delete both `AuthorizationActionsDropdown` (hardcoded) and `ServerDrivenActionsDropdown` (semi-dynamic). Replace with a single registry-driven `AuthorizationActionsDropdown` that reads from `ACTION_REGISTRY` for labels/icons and calls `onAction(actionName, authorization)`.

4. **Strip the main component body:** Remove all mutation hooks, useState calls, useCallback handlers, useToast, useConfirmDialog, and the duplicated capturableTotal calculation. The component now just renders what it receives as props.

5. **Remove the dead `isLoading` skeleton path** — it was always passed `false`.

6. **Clean up imports:** Remove `useCallback`, `useState`, `useToast`, `useConfirmDialog`, mutation imports, `AuthorizationStatus`, `AvailableActionsMap`. Add `ACTION_REGISTRY` and `EnrichedAuthorization` from `@/models`. Keep `usePropertyCurrencyLib` (still used by AuthorizationRow), `Spinner` (still used for pending overlay and actions loading).

Run lint and type check after. Commit with the message from the plan.
```

---

## Prompt 4: Create `<Authorizations />` component + clean up `ActionsSection`

**Effort:** `/effort medium`

```
Read the implementation plan at /Users/andrew.faulkner/projects/cloudbeds/docs/superpowers/plans/2026-06-26-paym-16841-authorization-widget-refactor.md

You're on the `feat/PAYM-16841-refactor-auth-widget` branch in mfd-folio. Tasks 1-4 are done.

Implement Tasks 5 and 6:

**Task 5 — Create the self-contained `<Authorizations />` component:**

Create `src/features/FolioTab/components/RightPanel/ActionsSection/components/Authorizations.tsx`:
- Uses `useFolioSourceIdentityContext()` for propertyId/sourceId/sourceKind
- Calls `useAuthorizationWidgetData()` with the right params
- Returns `null` when `isEmpty`
- Renders its own `ActionSectionItem` (icon=LockIcon, label=authorizations, isAccordion, hideAmountWhenExpanded) with `AuthorizationsAccordionContent` as the accordion content, passing all widget data fields as props
- Export from `components/index.ts`

**Task 6 — Remove authorization logic from `ActionsSection.tsx`:**

In `src/features/FolioTab/components/RightPanel/ActionsSection/ActionsSection.tsx`:
- Delete lines 74-89 (all auth data fetching: `useAuthorizationsFromCreditCards`, capturable total calc, paymentIds memo, `useQueryAvailableActions`)
- Replace the `canViewAuthorizations && authorizationsCount > 0` render block (lines 158-175) with: `{canViewAuthorizations ? <Authorizations /> : null}`
- Remove unused imports: `LockIcon`, `AuthorizationStatus`, `useAuthorizationsFromCreditCards`, `useQueryAvailableActions`, `AuthorizationsAccordionContent`
- Keep: `useMemo` (still used for arLedgers), `usePropertyCurrencyLib` (deposits), `useQueryInventoryCreditCardsList` (saved cards count)
- Add `Authorizations` to the import from `./components`

Commit each task separately. Run lint and type check after each.
```

---

## Prompt 5: Update tests

**Effort:** `/effort high`

```
Read the implementation plan at /Users/andrew.faulkner/projects/cloudbeds/docs/superpowers/plans/2026-06-26-paym-16841-authorization-widget-refactor.md

You're on the `feat/PAYM-16841-refactor-auth-widget` branch in mfd-folio. Tasks 1-6 are done. The refactoring is complete but tests need updating.

Implement Task 7: Update all affected test files.

**1. `src/features/.../components/__tests__/AuthorizationsAccordionContent.test.tsx`:**
- The component's props changed completely — it now receives `AuthorizationWidgetData` fields instead of raw authorizations + map
- Remove mocks for `useMutationCaptureAuthorization`, `useMutationVoidAuthorization`, `useConfirmDialog`, `useFolioSourceIdentityContext` — these are no longer called by the component
- Update test props to use `EnrichedAuthorization` objects (with `availableActions`, `is3DSPending`, `statusLabel`) instead of raw `Authorization` + `availableActionsMap`
- Props now include handler functions (`handleAction`, `handleCaptureSubmit`, `handleCaptureClose`) and state (`pendingIds`, `captureTarget`, etc.) that were previously internal
- Keep tests for: rows render correctly, pending state shows spinner, dropdown renders actions, capture modal appears
- Remove tests for: mutation callbacks, confirmation dialogs, toast notifications — these are tested in the hook test

**2. `src/features/.../ActionsSection/__tests__/ActionsSection.test.tsx`:**
- Remove mocks for `useAuthorizationsFromCreditCards` and `useQueryAvailableActions`
- Mock the new `Authorizations` component: `jest.mock('../components/Authorizations', () => ({ Authorizations: () => <div data-testid="authorizations" /> }))`
- Simplify authorization assertions: just check that `<Authorizations />` renders when `canViewAuthorizations` is true and doesn't render when false

**3. Verify hook tests pass:**
- Run: `npx jest src/models/authorizations/__tests__/useAuthorizationWidgetData.test.ts --no-coverage`

**4. Run the full test suite:**
- Run: `npm test -- --no-coverage`
- Fix any failures

Commit all test changes together with the message from the plan.
```

---

## Prompt 6: Final validation + push

**Effort:** `/effort low`

```
You're on the `feat/PAYM-16841-refactor-auth-widget` branch in mfd-folio.

Run the full validation suite:

1. npm run lint
2. npm run lint:ts
3. npm test -- --no-coverage

If all three pass, push the branch:

  git push -u origin feat/PAYM-16841-refactor-auth-widget

Then show me the git log for this branch (commits since dev) so I can review before creating the PR.
```
