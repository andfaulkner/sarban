# PAYM-16872: WCAG Payment SDK Accessibility Remediation

**Epic:** [PAYM-16872](https://cloudbeds.atlassian.net/browse/PAYM-16872)
**Source:** AudioEye Expert Accessibility Audit (June 15, 2026)
**Deadline:** ~28 days from June 24 = July 22, 2026
**Scope:** 8 WCAG 2.2 Level A/AA failures on the Payment page within the Payment SDK boundary
**Slack thread:** [#payments_devs June 24](https://cloudbeds.slack.com/archives/C04S9Q9JPA4/p1782324407333369)

## Context

Farrah's team has 111 total findings across the Booking Engine; Zorak moved 32 of the non-SDK ones to stage within the first week. The 8 below are the ones that fall within the Payment SDK boundary (used across PbL, BEng, and GX). Marcos needs to know which of these can be "done fairly easily" and a rough time estimate to give Farrah an ETA.

The SDK lives in `payment-sdk-workspaces` — primarily the `payment-sdk` and `payment-element-webcomponent` packages.

## Ticket-by-Ticket Assessment

### Tier 1: Easy (< 0.5 day each)

These are small, self-contained changes — text updates, adding an attribute, or removing a duplicate DOM element. Low risk.

| # | Ticket | Finding | What to do | Est. |
|---|--------|---------|------------|------|
| #104 | [PAYM-16874](https://cloudbeds.atlassian.net/browse/PAYM-16874) | Missing visual instruction for mandatory `*` fields (3.3.2, A, Medium) | Add a line of text near the form like "* indicates a required field." One-liner. | ~1 hr |
| #107 | [PAYM-16877](https://cloudbeds.atlassian.net/browse/PAYM-16877) | Non-descriptive "Learn More" link text (2.4.4, A, Very High) | Change link text from "Learn more" to something descriptive, e.g., "Learn more about secure payment processing." Text change only. | ~1 hr |
| #109 | [PAYM-16879](https://cloudbeds.atlassian.net/browse/PAYM-16879) | Identical "Learn More" link text pointing to different destinations (2.4.4, A, High) | Give each "Learn more" link unique text describing its destination. Same kind of change as #107 — can be done in the same PR. Note: audit says this also recurs on the Guests page, but that's outside SDK scope. | ~1 hr |

**Tier 1 total: ~3 hours.** These three could easily be a single PR.

### Tier 2: Moderate (0.5–1 day each)

Require understanding the component structure and testing with a screen reader, but the fix itself is straightforward.

| # | Ticket | Finding | What to do | Est. |
|---|--------|---------|------------|------|
| #106 | [PAYM-16876](https://cloudbeds.atlassian.net/browse/PAYM-16876) | "Learn More" link not keyboard operable (2.1.1, A, Very High) | The element rendering "Learn More" in the Secure Online Payment section isn't a proper `<a>` or `<button>`. Change it to a semantic interactive element so it's focusable and activatable via keyboard. | ~3 hrs |
| #110 | [PAYM-16880](https://cloudbeds.atlassian.net/browse/PAYM-16880) | Payment-method radio button receives keyboard focus twice (2.4.3, A, High) | Likely a focusable wrapper (`tabindex` on a `<div>` or `<label>`) around an already-focusable `<input type="radio">`. Find the duplicate and remove the redundant tabindex or nested interactive element. | ~3 hrs |
| #108 | [PAYM-16878](https://cloudbeds.atlassian.net/browse/PAYM-16878) | "Learn More" dialog: focus jumps to top of page, unclear role (4.1.2, A, High) | When the dialog opens, focus needs to move to the dialog content (not page top). Add `role="dialog"`, `aria-modal="true"`, and manage focus on open/close. Pairs naturally with #106 since it's the same element. | ~4 hrs |

**Tier 2 total: ~1.5 days.** #106 and #108 are the same "Learn More" element — fix them together. #110 is independent.

### Tier 3: Larger effort (~1–2 days each)

More involved structural changes. Need careful testing to avoid regressions in form behavior, validation, and cross-surface rendering (BEng, PbL, GX).

| # | Ticket | Finding | What to do | Est. |
|---|--------|---------|------------|------|
| #105 | [PAYM-16875](https://cloudbeds.atlassian.net/browse/PAYM-16875) | Payment fields not grouped into a semantic form (1.3.1, A, Very High) | Wrap payment inputs in `<form>` with `<fieldset>`/`<legend>`. Ensure all `<label>` elements are properly associated via `for`/`id`. This is structural — need to verify it doesn't break form submission behavior, validation flow, or CSS layout across all three surfaces. **Currently assigned to Andrew Faulkner.** | ~1 day |
| #103 | [PAYM-16873](https://cloudbeds.atlassian.net/browse/PAYM-16873) | Generic "Required field" error message, no field-specific guidance (3.3.3, AA, High) | Replace the generic "Required field" error with field-specific messages (e.g., "Card number is required," "Expiration date is required"). Touch the validation logic, error rendering, and possibly i18n/translations. Each field's error needs to be descriptive and announced to screen readers with `aria-describedby` or `aria-live`. More fields to cover and more testing surface than the other tickets. | ~1–2 days |

**Tier 3 total: ~2–3 days.**

## Summary

| Tier | Tickets | Est. time | Notes |
|------|---------|-----------|-------|
| Easy | #104, #107, #109 | ~3 hrs | Could be one PR |
| Moderate | #106, #108, #110 | ~1.5 days | #106 + #108 together (same element); #110 separate |
| Larger | #105, #103 | ~2–3 days | Structural / validation changes |
| **Total** | **8 tickets** | **~4–5 dev days** | |

## Natural Groupings for PRs

1. **"Learn More" fixes:** #106, #107, #108, #109 — all about the same set of "Learn More" elements. One PR covering keyboard operability, descriptive text, unique text per destination, and dialog focus management.
2. **Asterisk instruction:** #104 — standalone, trivial.
3. **Form semantic structure:** #105 — standalone structural change.
4. **Error messages:** #103 — standalone validation change.
5. **Radio focus:** #110 — standalone focus fix.

So realistically 3–4 PRs to cover all 8 tickets.

## Risk / Caveats

- **Cross-surface regression risk.** The SDK renders in BEng, PbL, and GX. Changes to form structure (#105) and validation messaging (#103) need testing across all three.
- **Translation strings.** Field-specific error messages (#103) may need new translation keys if the SDK is i18n-aware.
- **PCI timing conflict.** Marcos flagged that the PCI compliance audit starts in roughly the same window. Capacity is shared. The Tier 1 items are low-risk enough to ship quickly; Tier 3 items need scheduling around PCI work.
- **Guests page scope.** #109 notes similar issues on the Guests page — that's outside SDK scope per the epic, but worth flagging to Farrah's team.

## Status (as of June 30, 2026)

| Ticket | Status | Assignee |
|--------|--------|----------|
| PAYM-16873 | In Refinement | Unassigned |
| PAYM-16874 | In Refinement | Unassigned |
| PAYM-16875 | In Refinement | Andrew Faulkner |
| PAYM-16876 | In Refinement | Unassigned |
| PAYM-16877 | In Refinement | Unassigned |
| PAYM-16878 | In Refinement | Unassigned |
| PAYM-16879 | In Refinement | Unassigned |
| PAYM-16880 | In Refinement | Unassigned |
