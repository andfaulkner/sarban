---
paths:
  - "**/*.tsx"
  - "**/*.jsx"
---

# Design System and UX

All UI work in MFD **must** follow the **Cloudbeds Nebula design system**. The `cb-design` plugin provides the authoritative token specs and UX skills. When building, reviewing, or modifying any user-facing interface, you **must** invoke the appropriate `cb-design:*` skill:

| Skill | When to use |
|-------|-------------|
| `/cb-design:nebula-design-system` | Building new UI, implementing components, generating prototypes, auditing existing files against Nebula tokens (colors, typography, spacing, border-radius, shadows, capitalization) |
| `/cb-design:ux-audit` | Pre-launch quality sweep across accessibility, performance, theming, responsive design, and AI anti-patterns |
| `/cb-design:ux-accessibility` | Deep WCAG 2.1 AA conformance work — contrast ratios, keyboard nav, screen reader support, ARIA, focus management |
| `/cb-design:ux-clarify` | Improving unclear copy, error messages, labels, CTAs, tooltips |
| `/cb-design:ux-simplify` | Reducing visual noise, decluttering layouts, simplifying information architecture |
| `/cb-design:ux-harden` | Production-hardening against edge cases — text overflow, error states, concurrent operations |
| `/cb-design:ux-onboard` | Onboarding flows, empty states, first-run experiences, feature discovery |

**Mandatory usage:** When writing or modifying React components that render UI, always invoke `/cb-design:nebula-design-system` to validate against Nebula tokens. Do not use hardcoded colors, font sizes, spacing values, or border-radius values — use Nebula tokens. Source of truth for tokens is the `nebula/` folder bundled in the cb-design plugin. Source of truth for component APIs is `@cloudbeds/ui-library` (source repo: `mfd-nextgen-components`, imported as `mfdCommon/ui-library`).
