---
paths: ["**/*.ts", "**/*.tsx"]
---

All exported symbols — functions (including anonymous functions assigned to exported consts), types, interfaces, classes, and constants — must have JSDoc documentation. Apply this to symbols you create or modify, not to pre-existing undocumented exports in the same file. Barrel re-exports (`export { Foo } from './foo'`) don't need JSDoc — document at the source.

Start by explaining what the symbol does, then document non-obvious behaviour, constraints, and consequences. When a property's behaviour varies by state or condition, prefer a bullet list over burying multiple branches in prose. When a type-level doc enumerates what the type adds, prefer a numbered list. Inline comments within function bodies should still be minimal and only explain WHY.

Constants whose name and value already tell the full story (e.g., `export const MAX_RETRIES = 3`) don't need JSDoc. Add it when there's something the name doesn't convey — units, valid ranges, why that specific value was chosen.

## Line length

Use single-line `/** ... */` when the entire line (from column 1, including indentation) stays within 87 characters. Beyond that, use the multiline block form and wrap each content line at column 80.

## JSDoc tags

Use `@param` and `@returns` when the name and TypeScript type alone don't convey meaning — skip them when the types and names already tell the full story. Use `@throws` when a function throws on inputs that the type system allows. Use `@example` sparingly — only when usage is non-obvious. Use `@deprecated` when marking symbols for removal — always state what to use instead. Don't use `@type`, `@typedef`, or `@callback` — let TypeScript handle those.

## Examples

```ts
/**
 * Formats a cent amount as a localized currency string (e.g., "$12.50"). Uses
 * the user's configured locale for grouping separators and decimal marks.
 *
 * @param amount - Value in minor units (cents). Negative values produce a leading
 *   minus sign, not parentheses.
 * @param currency - ISO 4217 code. Unsupported codes fall back to the code itself
 *   as the symbol prefix (e.g., "XYZ 100").
 */
export function formatCurrency(amount: number, currency: string): string

/** Result of attempting to upload a file to remote storage. */
export interface UploadResult {
  /** Server-assigned object identifier. Absent until the server responds. */
  objectId?: string;
  /**
   * Number of bytes the server actually stored, which may differ from the
   * size of the local file:
   * - the server may truncate files over its size limit;
   * - the server may re-encode text to UTF-8.
   */
  storedBytes: number;
  /** MIME type detected by the server, which can differ from the one sent. */
  contentType: string;
}
```
