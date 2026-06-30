All exported symbols — functions (including anonymous functions assigned to exported consts), types, interfaces, classes, and constants — must have JSDoc documentation.

When a JSDoc comment would exceed 85 characters on a single line (counting from column 1, including leading whitespace), use the multiline block form:

```ts
/**
 * Longer descriptions wrap at the 85th column so lines stay
 * readable without horizontal scrolling.
 */
```

Single-line `/** ... */` is fine when the full line stays within 85 characters.
