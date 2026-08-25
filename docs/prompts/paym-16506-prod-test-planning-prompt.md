# PAYM-16506 Prod Test Planning

## Prompt

Investigate which properties to use for testing PAYM-16506 (Stripe Payment Element in Booking Engine) in production.

Context doc: `docs/tickets/paym/paym-16506-spe-beng-test-results.md`

The feature is gated by two LaunchDarkly flags that both must be ON:
- `feature.booking-engine.enable-stripe-payment-element-beng` (LD project: booking-engine)
- `feature.payment-processing.enable-stripe-payment-element` (LD project: default)

Tasks:
1. Check the current state of both flags in prod environments (prod-ga, prod-us1, prod-us2) - are they configured at all? Any existing targeting?
2. Check the SDK flag in stage-ga to see which properties are already targeted there - those are candidates for prod pilot since they've been validated on stage
3. For each candidate property, verify it has Stripe (Cloudbeds Pay) as its payment gateway
4. Check whether CashApp is enabled in those properties' Stripe configurations (this determines whether Cash App Pay will appear in the PE accordion)
5. Identify 2-3 low-risk prod properties for the initial pilot - ideally internal/test properties, not high-traffic customer properties
6. Document the recommended prod targeting plan: which properties, which environments, rollout order
7. Note any blockers (e.g. if the BENG flag doesn't have "Available on client-side SDKs" enabled in prod environments)

Output a markdown doc at `docs/tickets/paym/paym-16506-prod-test-plan.md` with the findings and a recommended rollout plan.

Do NOT modify any LaunchDarkly flags - this is read-only investigation.
