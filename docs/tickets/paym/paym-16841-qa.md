# PAYM-16841: Authorization Widget Refactor — Q&A

## Why `AuthorizationSection` instead of `Authorizations`?

Vova's original pseudo-code used `<Authorizations inventoryObject={...} />`. The component was initially named `Authorizations` but renamed to `AuthorizationSection` — "Authorizations" is too generic. It's not a list of authorizations, it's the self-contained authorization section in the folio actions panel (data fetching, business logic, and its own `ActionSectionItem`).

## Why does `useAuthorizationWidgetData` live in `ActionsSection/hooks/` instead of `src/models/authorizations/`?

The hooks in `src/models/authorizations/` are data-layer hooks — queries, mutations, data extraction (`useQueryAvailableActions`, `useMutationCaptureAuthorization`, `useAuthorizationsFromCreditCards`). `useAuthorizationWidgetData` is a UI orchestration hook — it composes those data hooks with UI state (pending IDs, modal state, confirmation dialogs, toasts). It lives next to the component that uses it, alongside the other `ActionsSection` hooks.

## Can we further reduce logic in ActionsSection?

After extracting `AuthorizationSection`, `ActionsSection.tsx` still owns data fetching and rendering for saved cards, deposits, AR, and commission. Could those be extracted into self-contained components the same way?

**Answer:** Not worth it. The remaining sections are straightforward query-render — they don't have the mutation/pending/modal complexity that made the authorization widget worth extracting. Applying the same pattern would create 3-4 new files to move ~10 lines each out of a parent that's already only 191 lines. That's abstraction for abstraction's sake.

The one minor point: `useQueryInventoryCreditCardsList` on line 54 only exists for the saved cards count. `AuthorizationSection` calls it internally too (React Query deduplicates, so no double fetch). Extracting saved cards into a `SavedCardsSection` would remove it, but it's a 5-line clickable row that opens a drawer — not worth a new file.

## Why does AuthorizationRow still take 4 props instead of 1?

The ticket says `AuthorizationRow` should receive "just the authorization." The PR gets it from 6 to 4 by putting `availableActions`, `is3DSPending`, and `statusLabel` on `EnrichedAuthorization`. The remaining 3 stay as props on purpose:

- **`onAction`** — the row needs to tell its parent "this action was clicked on this authorization" so the hook can route it (open the capture modal, show the void confirmation, etc.). Putting routing logic on the data object would mean the authorization model knows about UI flows, which breaks the hook/view separation the refactor establishes.
- **`isPending`** — transient mutation state (is a capture/void currently in flight?). Not a property of the authorization itself. Folding it into `EnrichedAuthorization` would mean recomputing the entire memoized array every time pending state changes, mixing ephemeral UI state with data state.
- **`isActionsLoading`** — query-level state (has the available-actions request resolved?), not per-authorization.

These are UI/interaction concerns that belong at the component boundary, not on the data model. Also documented as a Jira comment on PAYM-16841.

## Can we reduce the business logic in AuthorizationsAccordionContent further?

No — there's essentially none left. The file is 278 lines of pure rendering:

- **AuthorizationRow** — renders a single row from an `EnrichedAuthorization`. The only "logic" is conditional styling (`is3DSPending` ternaries) and choosing which action slot to show (dropdown / spinner / empty spacer).
- **AuthorizationActionsDropdown** — maps `availableActions` through the registry to menu items.
- **AuthorizationsAccordionContent** — maps authorizations to rows, renders the total footer, and conditionally renders the capture modal.

Zero hooks (besides `usePropertyCurrencyLib` in the row), zero state, zero callbacks defined in the file. Everything comes in via props. Splitting further would be for file-size reasons, not logic reasons.

## Is `handleAction` truly generic? (ticket condition #4)

The ticket flagged `handleAction` branching on `if action === 'capture' ... else if action === 'void'` as not truly generic. The initial refactor moved this branching from the view to the hook — better location, same pattern.

**Follow-up refactor:** Replaced the `if/else` with a `Record<ActionName, handler>` map. `handleAction` now does a map lookup (`actionHandlers[actionName]?.(authorization)`) instead of branching. Adding a new action means one entry in `ACTION_REGISTRY` (display config) + one entry in `actionHandlers` (execution logic). Can't collapse to just one entry because actions have fundamentally different execution flows — capture opens a modal, void shows a confirmation and mutates directly.

**Typing:** `ActionName` is derived from `ACTION_REGISTRY` via `keyof typeof ACTION_REGISTRY` (the registry uses `satisfies Record<string, ActionConfig>` to preserve literal keys). This threads through `AvailableAction.action`, `handleAction`, `actionHandlers`, and `onAction` callbacks. Adding a new action to the registry without adding a handler produces a compile error — `Record<ActionName, ...>` enforces completeness.

## What does `isDestructive` mean on an `ActionConfig`?

It means the action cancels or reverses the authorization — the authorization stops existing. Void is destructive because it cancels the hold on the card. Capture is not destructive even though it's irreversible and consequential — it completes the intended flow rather than undoing it. The flag controls the red styling on the dropdown menu item.
