# PAYM-16402: Mobile payment UX - card icon overlap + numeric keyboard

## Context

Two mobile UX issues on the booking engine checkout (Payment SDK). Observed on
Google Pixel 9 Pro / Chrome, but applicable to all mobile browsers.

**Ticket:** https://cloudbeds.atlassian.net/browse/PAYM-16402
**Surface:** Booking engine payment form via `@cloudbeds/payment-sdk`
**Processor path:** Tokenex (most booking engine properties)

### Issue 1 - Card brand icon overlaps card number input text on mobile

In `TokenexIFrameControl.tsx`, the card brand icon and Tokenex iframe sit in a
flex container. The icon Box has `paddingRight: '6px'` but neither element has
proper flex constraints (`flexShrink: 0` on the icon, `flex: 1` / `minWidth: 0`
on the iframe). On narrow mobile viewports, the iframe can expand under the
icon, causing the input text to be obscured.

### Issue 2 - Alphanumeric keyboard shown on digit-only fields

Card number, expiry, and CVV fields all show the full alphanumeric keyboard on
mobile instead of the numeric keypad.

- **Card number & CVV** (Tokenex iframes): The Tokenex SDK config uses
  `inputType: 'text'`, which renders `<input type="text">` inside the secure
  iframe. Changing to `inputType: 'tel'` renders `<input type="tel">`, which
  triggers the numeric keyboard on mobile.
- **Expiry** (native Chakra `<Input>`): Missing `inputMode="numeric"` and
  `pattern="[0-9]*"` attributes.

---

## Implementation Plan

### Repo requiring changes

Only **`payment-sdk-workspaces`** (branch from `main`).

### File changes

#### 1. Fix Tokenex iframe inputType for numeric keyboard

**File:** `packages/payment-tokenization/src/hooks/useTokenexContext.ts`

- `getTokenexConfigPCI()` (line 33): Change `inputType: 'text'` to
  `inputType: 'tel'`
- `getTokenexConfigCVV()` (line 50): Change `inputType: 'text'` to
  `inputType: 'tel'`

This is the most impactful change. It tells the Tokenex SDK to render
`<input type="tel">` inside its secure iframe, which triggers the numeric
keyboard on both Android and iOS.

#### 2. Fix expiry input for numeric keyboard

**File:** `packages/payment-tokenization/src/components/ui/controls/ExpiryControl.tsx`

- Add `inputMode="numeric"` and `pattern="[0-9]*"` props to the `InputControl`
  component (around line 21).
- `inputMode="numeric"` triggers the numeric keyboard on modern browsers.
- `pattern="[0-9]*"` is needed for older iOS Safari compatibility.

#### 3. Fix card brand icon overlap on mobile

**File:** `packages/payment-tokenization/src/components/ui/controls/TokenexIFrameControl.tsx`

In the flex container (lines 481-506):

- Add `flexShrink: 0` to the `<Box>` wrapping `<CardBrandIcon>` (line 489) to
  prevent the icon from being compressed.
- Add `flex: 1` and `minWidth: 0` to the Tokenex iframe wrapper `<div>`
  (line 499) so it fills remaining space without overflowing under the icon.
- Increase `paddingRight` from `'6px'` to `'8px'` for slightly more breathing
  room.

#### 4. Update existing tests

**File:** `packages/payment-tokenization/src/hooks/__tests__/useTokenexContext.spec.tsx`

- Update assertions that check `inputType` from `'text'` to `'tel'`
  (lines 71, 113).

**File:** `packages/payment-tokenization/src/components/ui/controls/__tests__/ExpiryControl.spec.tsx`

- Add test verifying `inputMode="numeric"` and `pattern="[0-9]*"` are on the
  rendered input element.

**File:** `packages/payment-tokenization/src/components/ui/controls/__tests__/TokenexIFrameControl.spec.tsx`

- Add test verifying the icon wrapper has `flexShrink: 0` and the iframe wrapper
  has `flex: 1`.

### Out of scope (note for future)

The Adyen path in `packages/payment-sdk/src/components/payment-methods/CreditCard/CreditCardForm.tsx`
also lacks `inputMode="numeric"` on its expiry and CVC `InputControl` fields.
This is a separate code path not used by the booking engine (which uses Tokenex)
and should be addressed in a follow-up ticket if needed.

The Stripe path uses Stripe Elements (external iframes) - `inputMode` is
controlled by Stripe and cannot be changed by us.

---

## Test Plan

### Automated tests

1. **Run existing test suite:**
   ```bash
   cd repos/payment-sdk-workspaces
   npm run test:payment-tokenization
   ```

2. **Verify updated tests pass:**
   - `useTokenexContext.spec.tsx` - inputType assertions updated to `'tel'`
   - `ExpiryControl.spec.tsx` - new assertion for inputMode/pattern
   - `TokenexIFrameControl.spec.tsx` - new assertion for flex layout

3. **Run full test suite:**
   ```bash
   npm run test
   ```

4. **Lint and format:**
   ```bash
   ./psw lint
   ./psw paf
   ```

### Manual testing - booking engine

Use the booking engine test URL or any property reservation page.

#### Desktop regression check

1. Open booking engine in desktop Chrome
2. Fill card number - verify card brand icon displays correctly
3. Fill expiry and CVV - verify keyboard/input behavior unchanged
4. Complete a test payment - verify no regression

#### Mobile - Android Chrome (required by AC)

1. Open booking engine on Android Chrome (or Chrome DevTools mobile emulation)
2. **Card number field:**
   - Tap to focus - verify numeric/phone keyboard appears (not QWERTY)
   - Type a card number - verify card brand icon does NOT overlap text
   - Verify icon is properly separated from the input with no text clipping
3. **Expiry field:**
   - Tap to focus - verify numeric keyboard appears
   - Type `12/25` - verify mask formatting works correctly
4. **CVV field:**
   - Tap to focus - verify numeric keyboard appears
   - Type `123` or `1234` - verify input works correctly

#### Mobile - iOS Safari (required by AC)

1. Open booking engine on iOS Safari (or BrowserStack)
2. Repeat steps 2-4 from Android testing above
3. Pay special attention to `pattern="[0-9]*"` working on expiry field (this is
   the iOS-specific fallback for `inputMode="numeric"`)

#### Edge cases

- Very narrow viewport (320px width) - verify card icon and input still don't
  overlap
- Long card number (19 digits, e.g. some Visa cards) - verify no overflow
- Card brand change (type Visa digits then switch to Mastercard) - verify icon
  updates without layout shift
- Empty card number (unknown brand) - verify default icon doesn't cause overlap

### Integration test with booking engine

```bash
cd repos/payment-sdk-workspaces
./psw beng
```

This builds the SDK and links it into the booking engine for live testing with
hot reload. Open the booking engine URL and test on a mobile device or emulator.
