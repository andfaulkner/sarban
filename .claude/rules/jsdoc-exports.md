All exported symbols — functions (including anonymous functions assigned to exported consts), types, interfaces, classes, and constants — must have JSDoc documentation.

Start by explaining what the symbol does, then document non-obvious behaviour, constraints, and consequences. For type properties, also cover where values come from, when they're undefined, what they affect downstream, and edge cases. Inline comments within function bodies should still be minimal and only explain WHY.

When a JSDoc comment would exceed 82 characters on a single line (counting from column 1, including leading whitespace), use the multiline block form:

```ts
/**
 * Longer descriptions wrap at the 82nd column so lines remain readable without
 * having to do horizontal scrolling.
 */
```

Single-line `/** ... */` is fine when the full line stays within 87 characters.
