# PAYM-17070 — Fix Add Payment amount field mis-parsing leading-decimal input (`.02` → $20.00)

## Context

**Ticket:** https://cloudbeds.atlassian.net/browse/PAYM-17070 (Major, VIP escalation from JET Luxury, assigned to Andrew)
**Slack:** https://cloudbeds.slack.com/archives/C010V8G4XQT/p1784128966113219 — Marcos approved picking this up now that the WCAG work is in review; Cindy wants it done within ~a week.

A customer with a $0.02 folio balance typed `.02` (no leading zero) into the Add Payment amount field and the field silently reformatted it to $20.00 / $0.20. Entering `0.02` works. This is a monetary-correctness bug affecting every amount field across the folio microapp (payments, refunds, charges, product pricing, room revenue, bulk payments, fiscal documents) and every other MFE consuming the shared component.

**Acceptance criteria (from ticket):** `.02` must become $0.02 (normalize — preferred) or be blocked with visible validation; `0.02`, `5`, `100`, `0.50` unaffected; typing/paste/backspace all covered; EU `,` decimal separators covered; a real (non-mocked) react-number-format test added; regression check across all consumers.

## Root cause (traced from installed library source; Step 1 test confirms empirically)

Component chain: mfd-folio `AmountInput` → federated `mfdCommon/FormFieldsWithValidation` → mfd-common `CurrencyInput.tsx` wrapping react-number-format (RNF) 5.4.5 `NumericFormat` with `decimalScale={precision}` + `fixedDecimalScale` (`repos/mfd-common/src/components/CurrencyInput/CurrencyInput.tsx:73-74`). `parseCurrency.ts` is faithful and must NOT change.

Two interacting defects:

1. **RNF formats a bare `.` as `.00`** — with `decimalScale=2 + fixedDecimalScale`, typing `.` into an empty field renders `"$ .00"` while RNF's internal numeric string is `"."` (`node_modules/react-number-format/dist/react-number-format.es.js:822-863`, `limitToScale` :143-150).
2. **CurrencyInput's controlled echo loop clobbers the caret** — the `onChange` handler (`CurrencyInput.tsx:93-101`) re-parses the *display* string via `parseCurrency` → emits `"0.00"`; the react-hook-form Controller echoes that back as `value`; RNF sees `"0.00" !== "."`, force-reformats to `"$ 0.00"`, and its caret-diff correction strands the caret in the integer part — the next digits (`0`, `2`) land left of the decimal → $20.00 (or $0.20 depending on caret). The `0.02` path survives because every echo round-trips to an identical formatted string (no-op reformat).

Ruled out: **RNF upgrade** (5.4.5 already installed; its partial #851 fix is gated on numeric `value === 0` and never matches this string-valued usage); **switching to `onValueChange`** (fixes the echo but changes the emitted string contract for every keystroke in every MFE — too broad for a VIP bugfix; candidate for a separate hardening ticket); **`isAllowed`** (silently drops the `.`, so `.02` → $2.00 — a different corruption); **removing `fixedDecimalScale`** (changes while-typing display for all consumers).

## Fix — normalize leading decimal separator at keystroke entry (mfd-common)

In `CurrencyInput.tsx`, intercept `onKeyDown`: when the pressed key is an allowed decimal separator (`[decimalSeparator, '.']`, mirroring RNF's own `allowedDecimalSeparators` default — covers EU `,` configs) **and no digits exist outside the current selection** (covers empty field, backspaced-to-empty, lone `-`, select-all-replace), `preventDefault()` and inject `0<decimalSeparator>` via the native input value setter + dispatched bubbling `input` event, caret placed after the separator. This routes the interaction onto the already-working `0.` typing path:

- `.02` → `$ 0.02` (the preferred AC path)
- Emitted `onChange` strings are byte-identical to today for all existing valid inputs — zero contract change for the ~30 MFEs consuming this at runtime
- `parseCurrency` and `fixedDecimalScale` display padding untouched
- `precision === 0` (JPY) skipped — RNF natively drops the separator there

`onPaste` normalization is added **only if** the Step-1 observation test shows paste actually produces a wrong value (the trace suggests paste emits correctly with only caret drift).

## Implementation steps (TDD order)

### Phase 1 — mfd-common (branch `fix/PAYM-17070-currency-input-leading-decimal` off `dev`)

1. **Failing real-RNF test first.** New file `src/components/CurrencyInput/__tests__/CurrencyInput.numberFormatIntegration.test.tsx`:
   - No mocking of `react-number-format` or `@/libs/currency` (unlike the existing fully-mocked `CurrencyInput.test.tsx`, which stays as-is).
   - Mock only `@cloudbeds/ui-library` `Input` as a thin `forwardRef` plain `<input>` passing through `value/onChange/onKeyDown/onPaste`.
   - A `ControlledHarness` with `useState` echoing `onChange` → `value` — **essential**: the bug does not reproduce without the echo loop.
   - Drive with `@testing-library/user-event`; assert display value + last emitted string + post-blur state.
   - Matrix: `.02`, `.5` (+blur), `.99`, controls (`0.02`, `5`, `100`, `0.50`), paste `.02`, paste-then-type, select-all-then-`.02`, backspace-to-empty-then-`.02`, EU config `,02` and `.02`, precision-0 `.5` (separator dropped, no injection), precision-3 `.025`, `-.5` with `allowNegative`, suffix symbol position.
2. **Run red, record actual corrupted outputs** for the PR description (confirms/corrects the inferred mechanism): `npx jest src/components/CurrencyInput/__tests__/CurrencyInput.numberFormatIntegration.test.tsx`.
3. **Implement:**
   - New pure helper `src/components/CurrencyInput/getLeadingDecimalNormalization.ts` — `({ value, selectionStart, selectionEnd, key, decimalSeparator, precision }) => { nextValue, nextCaret } | null`. Guards: `precision === 0` → null; key not in `[decimalSeparator, '.']` → null; digits outside selection → null. Pure → direct unit tests keep the 90% coverage gate happy. Repo conventions: `type` not `interface`, named exports, JSDoc on exports.
   - Edit `CurrencyInput.tsx`: destructure `onKeyDown` out of `inputProps` (line 65) so the spread can't overwrite it; compose consumer handler first; in the non-readOnly branch add the `onKeyDown` that applies the helper (preventDefault → native-setter write → `setSelectionRange` → dispatch `input`). Existing `onChange` (93-101) stays byte-identical.
4. **Lock parseCurrency behavior** (test-only, no source change): add to `src/libs/currency/__tests__/parseCurrency.test.ts`: `'$ .02'` → `'0.02'`, EU `'€ ,5'` → `'0.50'`, `'$ .'` → document current output.
5. `npm run check` + `npm run test:coverage:changes`.

### Phase 2 — mfd-common-mocks (test-infra sync, can trail the fix)

`repos/mfd-common-mocks/src/mfdCommon/Components/CurrencyInput/CurrencyInput.tsx` omits `decimalScale`/`fixedDecimalScale` entirely, so MFE test suites currently test non-runtime behavior. Mirror the real component (add both props + the same keydown normalization) and publish a minor bump (folio pins `^1.45.0` → `1.46.0`).

### Phase 3 — mfd-folio regression (branch off `dev`)

- Bump `@cloudbeds/mfd-common-mocks`; add a leading-decimal case to `src/components/AmountInput/__tests__/AmountInput.test.tsx` (type `.02` in the real RHF context → form state `0.02`).
- Run the full folio suite as the regression net for all consumers: AddPaymentForm, DetermineAmountFlow, RefundPaymentForm, AddTaxFeeForm, AdjustChargeForm, PriceInput, AddRoomRevenueForm, AddBulkPaymentForm, plus TransactionAmountInput (uses `CurrencyInput` directly — picks up the fix automatically). Existing display assertions may need `fixedDecimalScale` padding updates (`"5"` → `"$ 5.00"`) — that's the mock now matching runtime, review each individually.

## Verification (end-to-end)

1. Local module-federation run: mfd-docker-frontend env with folio pointed at local `mfdCommon` remote; Add Payment drawer on a stage property → type `.02` → `$0.02`; run the full manual matrix (controls, paste, backspace-to-empty, select-all).
2. EU-format property (`,` separator), precision-0 currency (JPY), precision-3 if available.
3. Smoke other folio consumers, incl. AddProductDrawer PriceInput (`min = 1/10^precision` — typing `.01` must now pass min validation) and CreateFiscalDocumentModal.
4. One non-folio consumer spot check (e.g. mfd-payments or mfd-manage) since the fix ships to all MFEs the moment mfd-common deploys.
5. Pre-merge cross-MFE stage testing via named manifest (`/cb-mfe:create-mfe-named-manifest`) pairing the mfd-common branch with folio `dev`.
6. Reproduce the customer's exact Loom scenario before/after.

## Rollout

- mfd-common merge to `dev` → continuous deploy; all MFEs pick up the fixed remote at runtime, no consumer releases needed. Mocks bump + folio test PR can trail.
- **No feature flag** — deterministic bugfix in a low-level shared input; threading an LD flag through `CurrencyInput` would itself be a cross-MFE API change. Raise the kill-switch question explicitly in the PR given the VIP escalation.
- If prod needs it before the normal train: `/cb-mfe:create-mfe-hotfix`.
- Ticket stays in "In Review" after PR — human-witnessed testing closes it, not automated verification.

## Risks / edge cases (all pinned in the test matrix)

- Native-setter + dispatched `input` event is the standard React-18 controlled-input bypass; validated by the userEvent tests.
- Select-all replacement guarded by checking digits *outside* the selection.
- RNF blocks deleting the separator when `fixedDecimalScale` is set, so "empty" is reached via full clear — covered.
- IME/mobile keyboards may send `key: 'Unidentified'` — the emitted value stays correct (parseCurrency normalizes); residual display-only risk, note in PR, optional `beforeinput` fallback later.
- mfd-folio's test mock resolves RNF 5.3.4 vs runtime 5.4.5 — the fix is separator-level and version-independent; note in PR.

## Critical files

- `repos/mfd-common/src/components/CurrencyInput/CurrencyInput.tsx` (edit)
- `repos/mfd-common/src/components/CurrencyInput/getLeadingDecimalNormalization.ts` (new)
- `repos/mfd-common/src/components/CurrencyInput/__tests__/CurrencyInput.numberFormatIntegration.test.tsx` (new)
- `repos/mfd-common/src/libs/currency/__tests__/parseCurrency.test.ts` (test-only additions)
- `repos/mfd-common-mocks/src/mfdCommon/Components/CurrencyInput/CurrencyInput.tsx` (sync)
- `repos/mfd-folio/src/components/AmountInput/__tests__/AmountInput.test.tsx` (regression test)
