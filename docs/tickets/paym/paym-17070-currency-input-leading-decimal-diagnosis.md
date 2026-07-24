# PAYM-17070 — CurrencyInput leading-decimal corruption (`.02` → $20.00)

## Diagnosis (traced from source, to be confirmed by Step 1 failing test)

Two interacting defects, both observable in real code:

**Defect A — react-number-format 5.4.5 formats a bare `.` as `.00` (no leading zero).**
`format()` (`node_modules/react-number-format/dist/react-number-format.es.js:822-863`): with
`decimalScale=2 + fixedDecimalScale`, `hasDecimalSeparator` is forced true (line 841) and
`limitToScale('', 2, true)` pads to `"00"` (lines 143-150). Typing `.` into an empty field renders
`"$ .00"` with the caret sitting after the separator. RNF's `numAsString` is `"."`.

**Defect B — CurrencyInput's controlled echo loop clobbers the caret.**
`CurrencyInput.tsx:93-101` re-parses the *display* string (`"$ .00"`) with `parseCurrency` →
`parseFloat(".00").toFixed(2)` → `"0.00"` and emits it. The consumer (RHF Controller /
`CurrencyInputFieldWithValidation`) echoes `"0.00"` back into the `value` prop. RNF sees
`value ("0.00") !== numAsString (".")` → force-reformats to `"$ 0.00"` and runs caret-diff
correction, which inserts a `0` *before* the separator and strands the caret in the integer part.
The next keystrokes (`0`, `2`) land left of the decimal → **$20.00** (or `$0.20`/other, depending
on where the caret lands — the exact corrupted output is what Step 1 records).

Why `0.02` works today: for every keystroke of the "good" path, the echoed normalized value
round-trips through `format()` to the *identical* formatted string (`"0"` → echo `"0.00"` →
`"$ 0.00"` which is what was already displayed), so the reformat is a no-op and the caret is
untouched. Only the leading-`.` state produces an echo whose reformat visibly differs.

**Approach 4 (upgrade RNF) is a dead end:** the lockfile already resolves `^5.3.1` → **5.4.5**
(current latest 5.x as of knowledge cutoff; npm registry is unreachable from the sandbox — verify
`npm view react-number-format version` at implementation time). 5.4.5 contains a *partial* fix for
this family of bugs (`isCharacterSame`, issue #851, es.js lines 1224-1236) but it is gated on
`value === 0` (numeric zero), which never matches our string-valued controlled usage.

## Chosen fix — Approach 2: normalize the leading decimal separator at entry

When a decimal-separator key is pressed and the field would contain **no digits outside the
current selection**, intercept the keystroke and insert `0<decimalSeparator>` as if the user had
typed it. This routes the interaction onto the already-working `0.` typing path, so:

- `.02` → `$ 0.02` (preferred AC path — normalize, don't block)
- emitted `onChange` string contract is **byte-identical** to today for every existing input
  (`0.02`, `5`, `100`, `0.50` untouched) — zero blast radius across the ~30 MFEs that consume
  this component at runtime via module federation
- `parseCurrency` untouched; `fixedDecimalScale` display padding untouched
- works for EU `decimalSeparator=','` because the guard mirrors RNF's own
  `allowedDecimalSeparators` default of `[decimalSeparator, '.']`
  (es.js `getSeparators`, lines 864-879)

Mechanism: `event.preventDefault()`, write the new value with the **native input value setter**
(the standard React-18 controlled-input bypass: `Object.getOwnPropertyDescriptor(
window.HTMLInputElement.prototype, 'value').set.call(input, next)`), set the caret after the
inserted separator, then `input.dispatchEvent(new Event('input', { bubbles: true }))`. RNF then
processes it through its normal `changeMeta` diff + caret correction exactly as a real `0.`
keystroke pair, and the existing `onChange` → `parseCurrency` emission runs unchanged.
(RNF invokes the consumer `onKeyDown` from inside its own handler — es.js line 1174 — and the
default insertion happens after all keydown handlers, so `preventDefault` from our handler is
effective.)

Paste of `.02`: by the same trace, the *value* comes out correct (`numAsString ".02"` → emitted
`"0.02"`), but the echo reformats `"$ .02"` → `"$ 0.02"` and may displace the caret. Add an
`onPaste` normalization (same guard, prepend `0` to clipboard text that starts with an allowed
separator, optionally after a `-`) **only if the Step-1 paste test shows an actual wrong value or
a follow-up-typing corruption** — decide from observation, not inference.

### Why not the other candidates
1. **`onValueChange` + emit `values.value`** — would also fix the echo (echoing `"."` round-trips
   to the same `"$ .00"`), but it changes the emitted contract for *every* keystroke in every MFE
   (`"5"` instead of `"5.00"`, transient `"0."` in RHF form state, values in API payloads built
   from form state). Too broad for a VIP bug fix. Worth a separate hardening ticket.
3. **`isAllowed`** — blocking the `.` keystroke silently *drops* it, so `.02` becomes `$2.00` (a
   different silent corruption) unless paired with visible validation; worse UX than normalizing.
5. **Drop/conditional `fixedDecimalScale`** — changes while-typing display for all consumers;
   highest regression risk; violates the "display behavior must not change" constraint.

## Step-by-step plan (TDD order)

### Phase 1 — mfd-common (`/Users/andrew.faulkner/projects/cloudbeds/repos/mfd-common`, branch off `dev`, e.g. `PAYM-17070-currency-input-leading-decimal`)

**Step 1 — Write the failing real-RNF test file first.**
New file: `src/components/CurrencyInput/__tests__/CurrencyInput.numberFormatIntegration.test.tsx`
- **No** `jest.mock('react-number-format')` and **no** `jest.mock('@/libs/currency')` (unlike the
  existing `CurrencyInput.test.tsx`, which stays as-is for prop-wiring coverage).
- Mock only `@cloudbeds/ui-library`'s `Input` as a thin `forwardRef` plain `<input>` that spreads
  all props and forwards the ref (Chakra Input needs a theme provider; RNF only needs a real DOM
  input via `getInputRef`/`customInput`). It must pass through `value/onChange/onKeyDown/onPaste`.
- Include a `ControlledHarness` using `useState` that echoes `onChange` → `value` — **this
  replicates the RHF Controller loop and is essential**; the bug does not reproduce without the
  echo.
- Drive with `@testing-library/user-event` v14 (`userEvent.setup()`, `user.type`, `user.paste`,
  `user.keyboard('{Backspace}')`), asserting both the rendered display value and the last emitted
  `onChange` string (and post-blur state, since `fixedDecimalScale` also pads on blur).

Observation matrix (all as AC-shaped assertions; run once *before* fixing and record the actual
corrupted outputs in the PR description — this confirms/corrects the inferred mechanism):
| Case | Config | Expected after fix |
|---|---|---|
| type `.02` | USD, `.`/`,`, precision 2 | display `$ 0.02`, emitted `0.02` |
| type `.5` then blur | USD | `$ 0.50` / `0.50` |
| type `.99` | USD | `$ 0.99` / `0.99` |
| type `0.02`, `5`, `100`, `0.50` | USD | unchanged vs today (regression pins) |
| paste `.02` into empty field | USD | `0.02` |
| paste `.02`, then type more digits | USD | no corruption |
| type `5`, select-all, type `.02` | USD | `0.02` (selection-replacement guard) |
| type `123`, backspace to empty, type `.02` | USD | `0.02` |
| type `,02` and `.02` | EU: sep `,`, thousands `.` | `0,02` (both — `.` is in RNF's allowed separators) |
| type `.5` | JPY-style precision 0 | separator dropped by RNF (`removeFormatting` line 932), no `0,` injected |
| type `.025` | precision 3 (BHD/KWD) | `0.025` |
| type `-.5` then blur | `allowNegative` | `-0.50` |
| type `.02` | `currencySymbolPosition: 'after'` (suffix) | `0.02` |

**Step 2 — Run it, confirm red, capture actuals.**
`npx jest src/components/CurrencyInput/__tests__/CurrencyInput.numberFormatIntegration.test.tsx`
If observed corruption differs from the trace above (e.g. RNF alone corrupts without the echo),
the chosen interception still applies — only the PR explanation changes. If paste cases pass
without help, skip the `onPaste` handler.

**Step 3 — Implement.**
- New file `src/components/CurrencyInput/getLeadingDecimalNormalization.ts` — a **pure** helper
  (repo convention: `type` not `interface`, named export, one concern per file), signature along
  the lines of:
  `({ value, selectionStart, selectionEnd, key, decimalSeparator, precision }) => { nextValue, nextCaret } | null`
  Guards: `precision === 0` → null; key not in `[decimalSeparator, '.']` → null; digits exist in
  `value.slice(0, selectionStart) + value.slice(selectionEnd)` → null (this covers empty field,
  backspaced-to-empty, lone `-`, select-all-replace). Otherwise splice `0${decimalSeparator}` at
  the selection, caret after the separator. Pure function → trivially unit-testable → keeps the
  90% coverage gate satisfied without JSDOM gymnastics.
- Edit `src/components/CurrencyInput/CurrencyInput.tsx`:
  - line 65: destructure `onKeyDown` (and `onPaste` if needed) out of `inputProps` alongside
    `onChange` so the spread at line 79 can't overwrite our handlers; compose the consumer's
    handler first.
  - non-readOnly branch (lines 89-102): add `onKeyDown` that calls the pure helper; on a hit:
    `preventDefault()`, native-setter write, `setSelectionRange(nextCaret, nextCaret)`, dispatch
    bubbling `input` event. Existing `onChange` (93-101) stays byte-identical.
  - `onPaste` (same guard, normalize clipboard text) only if Step 2 demands it.
- Iterate until the whole matrix is green.

**Step 4 — Lock parseCurrency behavior (no source change).**
Add cases to `src/libs/currency/__tests__/parseCurrency.test.ts`: `'$ .02'` → `'0.02'`,
EU `'€ ,5'` → `'0.50'`, `'$ .'` → documents current output (`'NaN'` from
`parseFloat('.').toFixed(2)`) so any future change there is deliberate.

**Step 5 — Existing test files.**
- `CurrencyInput.test.tsx` (fully mocked): keep; add one wiring assertion if the mock surface
  changes (it shouldn't — `onKeyDown` isn't part of the mocked `NumericFormat` contract).
- `CurrencyInputFieldWithValidation.test.tsx`: unchanged (mocks CurrencyInput entirely).
- Do **not** convert the old mocked file to real RNF — keep the fast prop-wiring tests and the new
  integration file separate.

**Step 6 — `npm run check`** (lint + typecheck + full test), plus
`npm run test:coverage:changes` for the coverage gate.

### Phase 2 — mfd-common-mocks (`/Users/andrew.faulkner/projects/cloudbeds/repos/mfd-common-mocks`)

`src/mfdCommon/Components/CurrencyInput/CurrencyInput.tsx` (the mock all MFE tests consume) uses
real RNF but omits `decimalScale`/`fixedDecimalScale` and the fix — this is why folio tests can't
see runtime behavior. Update it to mirror the real component: add `decimalScale={precision}`,
`fixedDecimalScale`, and the same keydown normalization (copy the pure helper). Publish a minor
version (folio pins `^1.45.0`, so `1.46.0`). Note: mocks resolve RNF 5.3.4 transitively in folio —
the fix is separator-level and version-independent, but say so in the PR.

### Phase 3 — mfd-folio regression (`/Users/andrew.faulkner/projects/cloudbeds/repos/mfd-folio`, branch off `dev`)

- Bump `@cloudbeds/mfd-common-mocks` to the new version.
- Add a leading-decimal case to `src/components/AmountInput/__tests__/AmountInput.test.tsx`
  (type `.02` inside the real RHF form context → form state `0.02`).
- Run the full folio suite as the cross-consumer regression net for the 8 AmountInput consumers
  (AddPaymentForm, DetermineAmountFlow, RefundPaymentForm, AddTaxFeeForm, AdjustChargeForm,
  PriceInput, AddRoomRevenueForm, AddBulkPaymentForm) + TransactionAmountInput. Because the mock
  now applies `fixedDecimalScale`, some existing folio assertions on displayed values may need
  padding updates (`"5"` → `"$ 5.00"`) — these diffs are *evidence the mock now matches runtime*,
  not regressions; review each individually.

### Phase 4 — Manual verification via module federation

1. Run local mfd-common in the dockerized MFE env (mfd-docker-frontend) with folio pointed at the
   local `mfdCommon` remote.
2. Add Payment drawer on a stage property: type `.02` → `$0.02`; full matrix (`0.02`, `5`, `100`,
   `0.50`, paste `.02`, backspace-to-empty-then-`.`, select-all-then-`.`).
3. EU-format property (`,` decimal separator), a precision-0 currency property (JPY), and a
   precision-3 currency if available.
4. Smoke the other consumers: refund, adjust charge, tax/fee, AddProductDrawer PriceInput
   (min = 1/10^precision — typing `.01` must now pass the min-0.01 validation), bulk payment, room
   revenue, CreateFiscalDocumentModal (direct `CurrencyInput` — picks up the fix automatically).
5. One non-folio consumer spot check (any MFE using `mfdCommon/FormFieldsWithValidation` or
   `mfdCommon/Components` CurrencyInput, e.g. mfd-payments/mfd-manage) since the fix ships to all
   MFEs at runtime the moment mfd-common deploys.
6. For pre-merge cross-MFE stage testing, cut a named manifest (`cb-mfe:create-mfe-named-manifest`)
   pairing the mfd-common branch with folio `dev`.

### Rollout notes
- **mfd-common merge to `dev` → continuous deploy; all MFEs consume the fixed remote at runtime
  with no consumer releases.** The mocks bump is test-infrastructure only and can trail.
- **Feature flag: not recommended.** It's a deterministic bug fix in a low-level shared input;
  threading an LD flag through `CurrencyInput` props would itself be a cross-MFE API change and is
  against convention for bug fixes. Raise it explicitly in the PR description given the VIP
  escalation; if the team insists on a kill switch, the flag check would live inside
  `CurrencyInput.tsx` gating only the `onKeyDown` handler.
- If prod needs it before the normal train, the hotfix path is `cb-mfe:create-mfe-hotfix`.

### Risks & edge cases (tracked in the test matrix above)
- **Programmatic insert + React 18 controlled input**: must use the native value setter (or
  `setRangeText`) so React's value tracker registers the dispatched `input` event; validated by
  the userEvent tests (userEvent fires real key events → our keydown path runs in jsdom).
- **Caret after insert**: we set it explicitly after the separator; RNF's own caret correction
  then runs on its normal path. Asserted by "continue typing after ." cases.
- **Select-all replacement**: guard checks digits *outside* the selection, not just field
  emptiness.
- **Backspace-to-empty then `.`**: covered — field has no digits, guard fires. Also note RNF
  itself blocks deleting the separator when `fixedDecimalScale` is set (es.js 1152-1160), so
  "empty" is reached via full clear.
- **thousandSeparator interplay**: irrelevant when no digits exist; EU config where
  `thousandSeparator='.'` still treats `.` as an allowed decimal separator on single-char insert
  (RNF `removeFormatting` line 931) — our guard mirrors that.
- **precision 0 (JPY)**: interception skipped; RNF drops the separator natively.
- **precision 3**: scale-agnostic (helper inserts only `0` + separator).
- **Negative amounts**: lone `-` contains no digits → typing `.` after `-` yields `-0.` correctly.
- **IME / mobile virtual keyboards**: keydown may arrive as `Unidentified`; the emitted *value*
  remains correct even if the display shortcut doesn't fire (parseCurrency still normalizes).
  Residual display-only risk; note in PR, optionally add a `beforeinput` fallback later.
- **Mock divergence**: mfd-common-mocks update (Phase 2) is what keeps consumer test suites honest
  going forward; without it, folio tests keep passing against non-runtime behavior.

### Critical files
- /Users/andrew.faulkner/projects/cloudbeds/repos/mfd-common/src/components/CurrencyInput/CurrencyInput.tsx
- /Users/andrew.faulkner/projects/cloudbeds/repos/mfd-common/src/components/CurrencyInput/__tests__/CurrencyInput.numberFormatIntegration.test.tsx (new)
- /Users/andrew.faulkner/projects/cloudbeds/repos/mfd-common/src/components/CurrencyInput/getLeadingDecimalNormalization.ts (new)
- /Users/andrew.faulkner/projects/cloudbeds/repos/mfd-common-mocks/src/mfdCommon/Components/CurrencyInput/CurrencyInput.tsx
- /Users/andrew.faulkner/projects/cloudbeds/repos/mfd-folio/src/components/AmountInput/__tests__/AmountInput.test.tsx
