# PAYM-16872: WCAG Legal Compliance Issues

Source: AudioEye Expert Accessibility Audit, `hotels.cloudbeds.com`, completed June 15, 2026. All findings are against the booking engine payment page (`/en/reservation/.../payment`). The payment form is rendered by the Payment SDK (`payment-sdk-workspaces`).

Parent epic: [PAYM-16872](https://cloudbeds.atlassian.net/browse/PAYM-16872)

## Tickets

| Ticket | Finding | WCAG Criterion | Level | Status | Assignee |
|--------|---------|----------------|-------|--------|----------|
| [PAYM-16873](https://cloudbeds.atlassian.net/browse/PAYM-16873) | #103 — Generic error messages | 3.3.3 Error Suggestion | AA | In Refinement | Unassigned |
| [PAYM-16874](https://cloudbeds.atlassian.net/browse/PAYM-16874) | #104 — Missing mandatory field visual indicators | 3.3.2 Labels or Instructions | A | In Refinement | Unassigned |
| [PAYM-16875](https://cloudbeds.atlassian.net/browse/PAYM-16875) | #105 — Form controls not grouped in `<form>` | 1.3.1 Info and Relationships | A | In Refinement | Andrew Faulkner |
| [PAYM-16876](https://cloudbeds.atlassian.net/browse/PAYM-16876) | #106 — "Learn More" link not keyboard operable | 2.1.1 Keyboard | A | In Refinement | Unassigned |
| [PAYM-16877](https://cloudbeds.atlassian.net/browse/PAYM-16877) | #107 — Non-descriptive "Learn More" link text | 2.4.4 Link Purpose (In Context) | A | In Refinement | Unassigned |
| [PAYM-16878](https://cloudbeds.atlassian.net/browse/PAYM-16878) | #108 — "Learn More" unclear functionality and focus handling | 4.1.2 Name, Role, Value | A | In Refinement | Unassigned |
| [PAYM-16879](https://cloudbeds.atlassian.net/browse/PAYM-16879) | #109 — Identical "Learn More" text linking to different destinations | 2.4.4 Link Purpose (In Context) | A | In Refinement | Unassigned |
| [PAYM-16880](https://cloudbeds.atlassian.net/browse/PAYM-16880) | #110 — Payment method radio button receives keyboard focus twice | 2.4.3 Focus Order | A | In Refinement | Unassigned |

## Grouping

The 8 findings cluster into three areas of work:

### 1. Form structure (#103, #104, #105)

All three are about the payment form's semantic HTML. The input fields aren't wrapped in a `<form>`, mandatory fields lack visual indicators, and validation errors are generic. These touch the same component tree and should be addressed together.

- **#105** (assigned to Andrew): Wrap payment form controls in a `<form>` with appropriate `<fieldset>`/`<legend>` grouping so assistive tech announces context on the first interactive element.
- **#104**: Add required-field visual indicators (asterisks or equivalent) with corresponding `aria-required` attributes.
- **#103**: Replace generic "invalid" error messages with field-specific suggestions (e.g., "Enter a valid card number" instead of "This field is invalid").

### 2. "Learn More" links (#106, #107, #108, #109)

Four findings about the same "Secure Online Payment" Learn More link. These are all facets of one problem: the link isn't a real `<a>` or `<button>`, uses generic text, and sends focus somewhere unexpected.

- Make the link a real `<a href="...">` or `<button>` (fixes #106 keyboard operability and #108 name/role/value).
- Replace "Learn More" with descriptive text like "Learn more about secure payment processing" (fixes #107 and #109).

### 3. Focus order (#110)

Payment method radio buttons receive keyboard focus twice — once on the radio input and once on its label or wrapper. Likely a duplicate `tabindex` or a clickable wrapper around an already-focusable `<input type="radio">`.

## Repo

All code changes are in `payment-sdk-workspaces`. The audited page is the booking engine integration, but the form markup is owned by the SDK.
