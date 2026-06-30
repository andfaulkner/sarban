# PAYM-16841: Authorization Widget Refactor — Q&A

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
