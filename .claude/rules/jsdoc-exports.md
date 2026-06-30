---
globs: ["*.ts", "*.tsx"]
---

All exported symbols — functions (including anonymous functions assigned to exported consts), types, interfaces, classes, and constants — must have JSDoc documentation. Apply this to symbols you create or modify, not to pre-existing undocumented exports in the same file. Barrel re-exports (`export { Foo } from './foo'`) don't need JSDoc — document at the source.

Start by explaining what the symbol does, then document non-obvious behaviour, constraints, and consequences. Inline comments within function bodies should still be minimal and only explain WHY.

For type and interface properties, also cover where values come from, when they're undefined, what they affect downstream, and edge cases:

```ts
/** Result of attempting to capture a previously authorized payment. */
export interface CaptureResult {
  /** Server-assigned ID. Absent until the gateway responds. */
  captureId?: string;
  /**
   * Minor-unit amount actually captured, which may be less than
   * requested when the gateway applies partial-capture limits.
   */
  capturedAmount: number;
  /** ISO 4217 code inherited from the original authorization. */
  currency: string;
}
```

Constants whose name and value already tell the full story (e.g., `export const MAX_RETRIES = 3`) don't need JSDoc. Add it when there's something the name doesn't convey — units, valid ranges, why that specific value was chosen.

## Line length

Use single-line `/** ... */` when the entire line (from column 1, including indentation) stays within 87 characters. Beyond that, switch to the multiline block form and wrap each content line at column 82:

```ts
/** Converts cents to a display string with currency symbol. */

/**
 * Converts cents to a display string with currency symbol. Rounds half-cents
 * toward positive infinity to match the gateway's rounding, which differs
 * from JavaScript's default banker's rounding.
 */
```

## JSDoc tags

Use `@param` and `@returns` when the name and TypeScript type alone don't convey meaning — a parameter called `id: string` that must be a UUID, a return value that can be `null` only when a specific condition holds, etc. Skip them when the types and names already tell the full story.

Use `@throws` when a function throws on inputs that the type system allows (e.g., a `string` param that throws on empty string). Use `@example` sparingly — only when usage is non-obvious or the function has multiple calling conventions.

Use `@deprecated` when marking symbols for removal — always state what to use instead.

Don't use `@type`, `@typedef`, or `@callback` — let TypeScript handle those.

## Example

Bad — restates the type signature and nothing else:

```ts
/**
 * @param amount - The amount.
 * @param currency - The currency.
 * @returns The formatted string.
 */
export function formatCurrency(amount: number, currency: string): string
```

Good — explains what matters:

```ts
/**
 * Formats a cent amount as a localized currency string (e.g., "$12.50").
 *
 * @param amount - Value in minor units (cents). Negative values produce
 *   a leading minus sign, not parentheses.
 * @param currency - ISO 4217 code. Unsupported codes fall back to the
 *   code itself as the symbol (e.g., "100 XYZ").
 */
export function formatCurrency(amount: number, currency: string): string
```
