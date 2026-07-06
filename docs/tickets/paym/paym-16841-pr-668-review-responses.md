# PAYM-16841 — PR #668 review responses

Responses to the review comments left by **@cb-vova** on
[mfd-folio PR #668](https://github.com/cloudbeds/mfd-folio/pull/668)
("Refactor authorizations widget into self-contained component").

Each section: a short summary of the comment as its title, the full comment
quoted, then either the fix applied or the reasoning for pushing back.

Legend: ✅ Fixed · 🚫 Pushed back · ➖ Already covered

---

## ✅ 1. `ActionConfig` allows `requiresConfirmation: true` with no title

**File:** `src/models/authorizations/actionRegistry.ts`

> Is this expected to have `requiresConfirmation:true` but confirmationTitle
> undefined? it seems not. But you don't explicitly say this in the type.
> consider
> ```ts
> ....
> confirmation?: {
>     title: string,
>     message: string,
>     ...
> }
> ....
> ```

**Fixed** — exactly as suggested. The four flat fields
(`requiresConfirmation` + optional `confirmationTitle` / `confirmationMessage` /
`confirmButtonLabel`) are replaced with a single optional `confirmation` object.
Presence of the object now *is* the "requires confirmation" signal, and `title`
/ `message` are required inside it, so the invalid state is unrepresentable.

```ts
export type ActionConfig = {
  label: string;
  successTitle: string;
  icon: ElementType;
  isDestructive: boolean;
  confirmation?: {
    title: string;
    message: string;
    confirmButtonLabel?: string;
  };
};
```

This also removed the `?? ''` fallbacks in the hook's `executeVoid`:

```ts
const config = ACTION_REGISTRY.void;
if (config.confirmation) {
  const isConfirmed = await showConfirmDialog({
    title: config.confirmation.title,
    message: config.confirmation.message,
    confirmButtonLabel: config.confirmation.confirmButtonLabel,
  });
  if (!isConfirmed) return;
}
```

---

## ✅ 2. Why expose both `isLoading` and `isActionsLoading`?

**File:** `src/features/.../hooks/useAuthorizationWidgetData.ts` (return object)

> Why do you need to expose both?

(paired with comment #4 below, on the same two fields in the type)

**Fixed** — `isLoading` was dead: it was hard-coded to `false` and never read by
any consumer. Removed it. The remaining `isActionsLoading` is genuine — it drives
the per-row action spinner while the Payment Processing Service actions query is
in flight — so it stays, now documented as such:

```ts
/** True while the Payment Processing Service actions query is in flight;
    drives the per-row action spinner. */
isActionsLoading: boolean;
```

---

## ✅ 3. `isPending` should be a property of the authorization, not view logic

**File:** `src/features/.../components/AuthorizationsAccordionContent.tsx`

> Q: is there a reason to not have it property of authorization?
>
> authorization.isPending vs pendingIds.has(authorization.authorizationId)
>
> this smells because ui have logic and if you need to know if payment is
> pending somewhere else you'll repeat this code again

**Fixed** — the view no longer does `pendingIds.has(...)`. The hook (which owns
the `pendingIds` set) now computes the flag during enrichment and exposes it on
each row as `authorization.isProcessing`. `pendingIds` is dropped from the public
`AuthorizationWidgetData` surface entirely.

`EnrichedAuthorization` is the view-model (it already carries derived fields like
`availableActions` and `statusLabel`), so a per-row "an action is in flight" flag
belongs there rather than as a `Set` the view has to probe.

```ts
// hook — enrichAuthorizations now receives pendingIds
isProcessing: pendingIds.has(authorization.authorizationId),
```
```tsx
// view — no logic, just reads the field
<AuthorizationRow authorization={authorization} onAction={handleAction} ... />
// inside the row:
const { isPending, isProcessing, ... } = authorization;
```

> **Note:** I named it `isProcessing`, not `isPending`, deliberately — see #9.
> `isProcessing` = a capture/void mutation is in flight (transient client
> state); `isPending` now means the authorization's *server* status is pending.
> Two different concepts, so two clearly different names.

---

## ✅ 4. How available actions are loaded should be hidden from the UI

**File:** `src/features/.../hooks/useAuthorizationWidgetData.ts` (type)

> why does UI need both? how the available actions loaded should be hidden for
> IU

**Fixed (partial, with a caveat).** The dead `isLoading` is gone (see #2). On the
deeper point — the UI shouldn't know actions come from a separate async source —
the row does still need *some* signal to show a spinner in the action slot while
actions resolve, so a single loading flag remains. It is now the *only* loading
field and is named/documented for exactly that purpose (`isActionsLoading`). The
row never sees the query, the map, or the fetch — only the boolean.

---

## 🚫 / ✅ 5. Why `isEmpty`? Could the hook return `undefined` instead?

**File:** `src/features/.../hooks/useAuthorizationWidgetData.ts` (type)

> why isEmpty needed? can't we have a undefined response?
> ```ts
> const widgetData = useAuthorizationWidgetData(...);
> if(widgetData === undefined) {
> }
> ```

**Partially fixed — `isEmpty` removed; the `undefined`-return suggestion pushed
back on.**

- `isEmpty` removed: it was just `count === 0`, redundant. The consumer
  (`AuthorizationSection`) now checks `widgetData.authorizations.length === 0`.
- Returning `undefined` from the hook: **declined.** This hook unconditionally
  calls `useState`, `useMemo`, `useCallback`, `useQuery*`, `useToast`, etc. By the
  rules of hooks it must run all of them on every render and therefore always has
  a value to return; it can't "become undefined" partway. Returning `undefined`
  at the end would mean the hook still did all its work but hides it behind an
  `undefined`, which is less clear than a plain length check and buys nothing.
  The `null`-render decision is a *view* concern and lives correctly in
  `AuthorizationSection`.

---

## ✅ 6. Is `count` different from `authorizations.length`?

**File:** `src/features/.../hooks/useAuthorizationWidgetData.ts` (type)

> is count different from authorizations.length?

**Fixed** — it wasn't (`const count = authorizations.length`). Removed the
redundant field. `AuthorizationSection` reads `widgetData.authorizations.length`
for the `ActionSectionItem` count.

---

## 🚫 7. Two methods for capture — will every operation add methods?

**File:** `src/features/.../hooks/useAuthorizationWidgetData.ts` (type)

> why do you need 2 new methods for capture only? will this require adding new
> methods for other oprerations?

**Pushed back (with reasoning).** `handleCaptureSubmit` and `handleCaptureClose`
are not "capture business logic methods" — they are the controlled
`onSubmit` / `onClose` callbacks of the `CaptureAuthorizationModal`. Any modal
that collects input needs a submit and a close handler; that's inherent to having
a modal, not to the action registry.

Capture is the *only* action that opens an interactive modal (it needs a
partial-amount input). Void — and every other confirm-only action — goes through
the generic `handleAction` + `ACTION_REGISTRY[...].confirmation` path and adds
**zero** new methods. So the answer to "will this require adding new methods for
other operations?" is: no, not for confirm-only actions.

Building a generic "modal-orchestration" abstraction for the single modal we have
today would be premature (YAGNI). If a second modal-based action appears (e.g.
scheduled capture), that's the point to extract the pattern — and it'd be a
`handleModalSubmit`/`handleModalClose` pair regardless of registry design.

---

## ✅ 8. Why a unique currency formatter for the auth widget?

**File:** `src/features/.../hooks/useAuthorizationWidgetData.ts` (type)

> why do you need uniq currency formatter for auth widget? is there a difference
> how amount is formatted here and in the rest of application?

**Fixed** — there's no difference; it was the standard `usePropertyCurrencyLib`
formatter. Threading it through the widget-data object was needless indirection
(and, as comment #10 spotted, the row was calling `usePropertyCurrencyLib`
*directly* anyway). `formatCurrency` is removed from `AuthorizationWidgetData`.
The two views that format money now call `usePropertyCurrencyLib()` themselves:

- `AuthorizationsAccordionContent` — the row already did; the footer total now
  does too.
- `AuthorizationSection` — for the collapsed-header amount.

---

## ✅ 9. `is3DSPending` is a bad name; how does it differ from `isPending`?

**File:** `src/features/.../components/AuthorizationsAccordionContent.tsx`

> what's the difference between is3DSPending (this is a bad name. I pointed it in
> another comment, so I'm asking about the behavior) and isPending?

**Fixed — renamed, and the name was also inaccurate.**

The two concepts:
- **status pending** — the authorization's server payment status is `pending`
  (greyed out, no actions, excluded from the capturable total).
- **mutation in flight** — a capture/void is currently running for that row
  (spinner overlay, controls disabled).

The old name `is3DSPending` asserted the *cause* was 3DS, but the code doesn't
establish that — `useAuthorizationsFromCreditCards` maps any
`payment_status === 'pending'` to `AuthorizationStatus.Pending`, with no 3DS
check. So "3DS" was an unfounded claim.

Rename applied:
- `is3DSPending` → **`isPending`** (reflects `AuthorizationStatus.Pending`, the
  actual source of truth).
- the mutation-in-flight flag → **`isProcessing`** (see #3).

Now the two are clearly distinct in both meaning and name, and neither over-claims.

---

## ✅ 10. Row calls `usePropertyCurrencyLib` directly — sign the formatter isn't needed in the data

**File:** `src/features/.../components/AuthorizationsAccordionContent.tsx`

> it looks like a sign that formatCurrency is not needed in AuthorizationWidgetData ?

**Fixed** — correct, it wasn't. Same change as #8: `formatCurrency` is removed
from `AuthorizationWidgetData`; the row keeps its direct `usePropertyCurrencyLib`
call, and the footer/header do the same.

---

## 🚫 11. How will you switch to the new backend method — conditional hook?

**File:** `src/features/.../components/AuthorizationSection.tsx`

> how are you going to switch to the new backed method? it seems like it has to
> be here:
> ```ts
> const widgetData = ffNewAuthListEndpoint ? useAuthorizationWidgetDataAnother(...): useAuthorizationWidgetData(...);
> ```
> ? is this your intention?

**Pushed back — the suggested pattern is a rules-of-hooks violation.**

You can't call one of two hooks conditionally on a flag:
`ff ? useHookA() : useHookB()` changes the hook call order between renders and
React forbids it (`react-hooks/rules-of-hooks`). It would break as soon as the
flag flips at runtime.

The correct way to swap a backend behind a flag is to keep a single hook and
branch on the flag **inside** it — which is exactly the pattern already in use:
`useQueryAvailableActions` gates its request on `isTerminalAuthEnabled`
(`queryEnabled`), and `enrichAuthorizations` chooses default vs. server-driven
actions based on the same flag. So the migration path for a new list endpoint is
to add its query inside `useAuthorizationWidgetData` (flag-gated), not to swap
hooks at the call site.

The encapsulation this PR introduces actually *helps* that migration: the call
site (`AuthorizationSection`) stays untouched; only the hook's internals change.

---

## ✅ 12. `isActionsLoading` leaks that actions load separately from authorizations

**File:** `src/features/.../hooks/useAuthorizationWidgetData.ts` (return object)

> this parameter is internal implementation artifact of the backed you have now
> and you shouldn't expose it. outside of this hook nobody knows that events are
> loading independently from authorization for the clients of this hook there is
> only authorization list loading

**Fixed — flag removed from the public surface.** The underlying modeling flaw
was real regardless of the comment: during loading, rows carried
`availableActions: []`, conflating "no actions" with "not known yet", and the
widget-level `isActionsLoading` boolean existed purely to disambiguate the two.

Now `EnrichedAuthorization.availableActions` is `AvailableAction[] | undefined`:
- `undefined` — actions for the row are not resolved yet (action slot renders a
  spinner);
- `[]` — known: no actions;
- non-empty — the actions dropdown.

`isActionsLoading` is gone from `AuthorizationWidgetData` entirely. Same
enrichment pattern as `isProcessing` (#3). Note: the comment taken literally
("there is only authorization list loading") would mean one widget-level
`isLoading` gating everything — declined; rows from the credit-cards query
render immediately today and actions resolve into their slots, and collapsing
to a single flag would regress that progressive rendering.

---

## 💬 13. Follow-up: migration to a new list endpoint will reorganize the hook anyway

**File:** `src/features/.../hooks/useAuthorizationWidgetData.ts:133`

> all this code is about constructing value from backed and adding new backend
> won't be like this … you'll have to again reorganize this code

**Open discussion — no code change.** This is a continuation of #11 about a
hypothetical future endpoint. Left for a human reply; the encapsulation keeps
`AuthorizationSection` untouched either way.

---

## ➖ CI: ai-pr-reviewer branch-coverage note

The bot flagged (on the now-outdated commit `bb966f2`) that the
`!isTerminalAuthEnabled` branches and the void-confirmation-cancelled path were
untested. **Already covered** by later commits — see
`useAuthorizationWidgetData.test.ts`:
- "assigns default capture/void actions when TerminalAuth FF is off"
- "assigns no actions for 3DS pending auths when TerminalAuth FF is off"
- "handleAction for void does not mutate when confirmation is cancelled"

No further action needed.

---

## Verification

- `npx jest src/features/FolioTab/components/RightPanel/ActionsSection` →
  **12 suites, 195 tests passing**.
- `npx tsc --noEmit` → no errors in any touched file (the 5 pre-existing repo
  errors are all in unrelated features: RefundPaymentDrawer, AddProductDrawer,
  CreateFiscalDocumentModal, LearnMoreAboutNewFolioModal).
- `npx biome check` on the 5 changed source files → clean.

## Verification (round 2 — 2026-07-06)

- `TZ=UTC npx jest --ci --coverage` → **486 suites, 4967 tests passing**;
  global branch coverage **90.1%** (was 89.98%, threshold 90%). The lift came
  from a new `AuthorizationSection.test.tsx` (6 tests) covering the previously
  untested sourceKind/`profileId` branches.
- `npx biome check` (all 1495 files) → clean; fixes the CI lint failure in the
  `useAuthorizationWidgetData.test.ts` mutation mock.
- 4 suites fail locally without `TZ=UTC` (date off-by-one in
  CreateFiscalDocumentModal, DiscrepancyBlockersAlert, AddPaymentDrawer) —
  pre-existing local-timezone artifacts, green in CI.
