# Payments Monthly Shareout — June 16, 2026

Period: May 27 – June 16 (2.5 weeks)

## Import Cards Page — Shipped & Polished

**PAYM-16545** — Full UX overhaul of the Import Cards page: copy updates, layout fixes, and bug fixes. Wired it into the legacy menu and navigation across 4 repos (mfd-payments, mfd-core, mfd-common, mfd-heads-and-beds).

**PAYM-16709** — Fixed a background glitch on reservation select that surfaced after the initial ship.

### PRs

- mfd-payments#574 — Import Cards page UX overhaul, copy updates, and bug fixes
- mfd-core#2086 — Register import-cards in legacy menu
- mfd-common#2964 — Always render /import-cards route
- mfd-heads-and-beds#806 — Update card import icon to navigate to /import-cards
- mfd-payments#588 — Fix background glitch on reservation select

## Card Reader Stability Fixes

**PAYM-16513** — Fixed paste interception in the card reader to only trigger on valid card data. Previously it was intercepting all paste events. Shipped as payment-tokenization 3.7.1.

**PAYM-16602** — Fixed card form state leaking between reservations when switching in CTC. Reset card reader store on mount. Shipped as payment-tokenization 3.8.0.

Both required SDK bump + propagation through mfd-common and mfd-payments.

### PRs

- payment-sdk-workspaces#451 — Only intercept paste events containing valid card data
- mfd-payments#579, mfd-common#2997 — Bump payment-tokenization to 3.7.1
- payment-sdk-workspaces#456 — Reset card reader store on CTC mount
- mfd-core#2150 — Clear card form state between reservations
- mfd-payments#599, mfd-common#3054 — Bump payment-tokenization to 3.8.0

## Pay By Link Fix

**PAYM-16535** — Fixed text overlap with long property names in the PBL UI.

### PRs

- payment-sdk-workspaces#453 — Prevent text overlap with long property names

## Module Federation Fix

**PAYM-16694** — Added `./` prefix to Module Federation `exposes` keys in mfd-folio and mfd-common-permissions. Was breaking federation resolution.

### PRs

- mfd-folio#616 — Add ./ prefix to exposes keys
- mfd-common-permissions#809 — Add ./ prefix to exposes keys

## In Progress: Authorization Widget Pre-Pilot

**PAYM-16579** — Pre-pilot fixes for the authorization widget in mfd-folio.

### PRs

- mfd-folio#586 — Authorization widget pre-pilot fixes (open)

## Summary

- 5 tickets shipped, 1 in flight
- ~15 merged PRs across 6 repos
- Theme: polished Import Cards to production quality, fixed card reader edge cases in the SDK, started pre-pilot work on the authorization widget
