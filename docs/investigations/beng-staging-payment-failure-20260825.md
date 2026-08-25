# Booking Engine Staging Payment Failure Investigation

**Date:** 2026-08-25
**Reporter:** Andrew Faulkner
**Status:** Root cause + "why now" identified - staging mapping Redis lost its data ~00:30-01:00 UTC Aug 25 and is self-healing via Kafka CDC replay. See "Follow-up Investigation" section at the bottom.

## Symptom

All booking engine workflows on staging fail at the payment step. The popup opens but the payment SDK cannot initialize. The user sees:

> **Error Completing Reservation**
> Something went wrong and the booking can't be confirmed. Please contact us to complete the booking.

Confirmed on US2 staging (`us2.cloudbeds-stage.com`) with property 177070 and property 20714336047283 (Taco House). The user reports this was working ~2 hours before the investigation started (~01:00-02:00 UTC Aug 25).

## Console Error (from user's browser)

```
GET https://api.cloudbeds-stage.com/mapping/v1.0/mfd/property?id=177070 404 (Not Found)

[PSDK] [useMappingService.ts] queryMappingService :: [stage] Error while connecting to mapping service:
  AxiosError: Request failed with status code 404

[PSDK] [useMappingService.ts] useMappingService :: Error: Mapping service returned error

[PSDK] [usePaymentElementSettingsV2.ts] usePaymentElementSettingsV2 ::
  Settings fetch error: Error: Entity not found

[PSDK] [PaymentElement.tsx] settingsErrors :: Cannot fetch settings: Entity not found
```

This error loops continuously.

## Error Chain (confirmed)

```
1. Payment SDK calls mapping service to resolve property's island URL
   GET api.cloudbeds-stage.com/mapping/v1.0/mfd/property?id=177070
   -> 404 (staging mapping service returns 404 for ALL properties)

2. SDK falls back to hardcoded DefaultMappingUrls in useMappingService.ts:28-31
   -> baseUrl: 'https://hotels.cloudbeds.com' (PRODUCTION)
   -> apiUrl: 'https://api.cloudbeds.com' (PRODUCTION)

3. SDK calls payment settings on PRODUCTION using staging API key
   POST https://hotels.cloudbeds.com/payment/PaymentElement/v2/settings
   Authorization: Bearer <staging_payment_hash>
   -> "Entity not found" (production PCS doesn't have staging property config)

4. SDK fires onError -> popup sends cb-bookingengine-payment-error via postMessage
   -> parent shows generic error modal
```

## Code Path (traced)

```
ExternalPaymentPage.tsx
  -> initialize() sends 'cb-bookingengine-payment-page-loaded' to parent
  -> parent sends 'cb-bookingengine-payment-page-init-data' with props (incl. apiKey)
  -> ExternalPaymentPage renders <PaymentProcessor {...initProps}>
    -> <PaymentComponent apiKey={apiKey} env={env} propertyId={propertyId} ...>
      -> <PaymentElement> (from @cloudbeds/payment-sdk)
        -> useMappingService(propertyId, env)        // FAILS: 404
          -> falls back to DefaultMappingUrls         // hotels.cloudbeds.com
        -> usePaymentElementSettingsV2(apiKey, propertyId, filters, baseUrl)
          -> POST {baseUrl}/payment/PaymentElement/v2/settings
          -> "Entity not found"                       // wrong server
        -> onError fires
```

## Verified Facts

| Check | Result |
|-------|--------|
| Mapping service health (`/mapping/v1.0/health`) | 200 OK, Redis connected, uptime ~3.8 days |
| Mapping service property lookup (staging, ANY property) | 404 for ALL properties, ALL islands |
| Mapping service property lookup (production, property 177070) | 200 OK, returns correct island data |
| Payment settings with correct URL + correct Bearer token | 200 OK, returns Stripe + PayPal config |
| Payment settings without Bearer token | 401 Unauthorized |
| Payment settings on production with staging API key | "Entity not found" |
| Property API (`/booking/property_info`) | 200 OK, returns valid `payment_hash` |
| Booking engine page load (search, rooms, guest details) | Works fine |
| CDN bundle serving | Works fine |

## Mapping Service Details

- **Service:** `mfd-ma-mapping-sync` (Java, syncs property-to-island mappings)
- **Runtime:** Node.js v22.6.0 with Redis
- **Build:** `release/v2026.06.30.113334` (built June 30, 2026)
- **Uptime:** ~331,789 seconds (~3.84 days, restarted ~Aug 21)
- **Last code change:** June 30, 2026
- **Staging endpoint:** `api.cloudbeds-stage.com/mapping/v1.0/mfd/property?id=<propertyId>`
- **Returns 404 for ALL properties on ALL staging islands** (us1, us2, api/GA)
- Redis is connected per health check but appears to contain no property data

## SDK Fallback Code

`payment-sdk-workspaces/packages/payment-sdk/src/queries/useMappingService.ts`:

```typescript
const DefaultMappingUrls = {
  apiUrl: 'https://api.cloudbeds.com',       // PRODUCTION
  baseUrl: 'https://hotels.cloudbeds.com',   // PRODUCTION
};

// In the catch block when mapping service fails:
setBaseUrl(
  localStorage.getItem('__paym_sdk_base_url') || DefaultMappingUrls.baseUrl
);
```

The fallback is hardcoded to production URLs. When the mapping service fails on staging, the SDK sends requests to production, which doesn't recognize staging properties.

## Why the Main Page Works But the Popup Doesn't

The **main booking engine page** uses its own `PaymentSettingsService.fetchSettings()` (in `data-layer/api/services/payment.ts`) which calls `getExternalPaymentBaseUrl()` - this correctly resolves to the current staging URL. So the `resolveEligibleMethods` call on the main page succeeds.

The **popup** renders the payment SDK fresh via `<PaymentElement>`, which uses `useMappingService` to resolve URLs. The mapping service fails, the SDK falls back to production, and the settings call fails.

## Theories Investigated and Eliminated

| Theory | Status | Evidence |
|--------|--------|----------|
| LaunchDarkly flag change | Eliminated | User confirms flags are in same state as when it worked |
| PR #1668 (payment flag cleanup) | Eliminated | Deployed at 17:29 UTC, ~8+ hours before failure |
| PR #1674 (a11y fix) | Eliminated | Only adds screen reader announcements, no payment logic |
| PCS deployment to stage-us2 | Eliminated | PR #632 only touches PayByLink synthesis, not auth/settings |
| Stripe PE flag toggles (by user) | Eliminated | Restored to original state, unrelated flags |
| Popup blocker | Eliminated | Popup opens, SDK fails inside it |
| Payment settings API broken | Eliminated | Works with correct URL + Bearer token |
| API key (payment_hash) invalid | Eliminated | Works when tested directly |

## Open Question: Why Now?

The mapping service appears to have been returning 404 on staging for all properties. It's unclear when this started - the service was restarted ~3.8 days ago (Aug 21) and its codebase hasn't changed since June 30. Possible triggers:

1. **Redis data loss** - mapping service Redis had property data that was recently flushed
2. **Sync job failure** - the `mfd-ma-mapping-sync` process stopped populating data
3. **Infrastructure routing change** - the `/mapping` route on `api.cloudbeds-stage.com` was reconfigured
4. **Previous workaround expired** - `localStorage.__paym_sdk_base_url` was set in the user's browser and was recently cleared (unlikely to be universal)
5. **The external payment popup was previously not exercised** - if the flow recently changed from inline to popup (but timing doesn't match)

## Workaround

In browser console on the booking engine page:
```javascript
localStorage.setItem('__paym_sdk_base_url', 'https://us2.cloudbeds-stage.com');
localStorage.setItem('__paym_sdk_api_url', 'https://api.cloudbeds-stage.com');
```
The SDK checks localStorage before the mapping service (line 47-53 of `useMappingService.ts`).

## Fix Options

### A. Fix the mapping service (root cause)
Restore property-to-island data in the staging mapping service's Redis. Check `mfd-ma-mapping-sync` sync jobs.

### B. Fix SDK fallback (defense in depth)
Change `DefaultMappingUrls` in `useMappingService.ts` to use `window.location.origin` instead of hardcoded production URLs, so the SDK stays on the correct host when the mapping service is down.

### C. Pass baseUrl from booking engine (bypass mapping service)
Have the booking engine pass the resolved base URL directly to the SDK via props, so the SDK doesn't need the mapping service at all.

## Key Files

| File | Location | Role |
|------|----------|------|
| `useMappingService.ts` | `payment-sdk-workspaces/packages/payment-sdk/src/queries/` | Resolves property island URL, has production fallback |
| `usePaymentElementSettingsV2.ts` | `payment-sdk-workspaces/packages/payment-sdk/src/queries/` | Fetches payment settings using baseUrl from mapping service |
| `PaymentElement.tsx` | `payment-sdk-workspaces/packages/payment-sdk/src/components/payment-element/` | Main SDK component, wires mapping -> settings -> render |
| `ExternalPaymentPage.tsx` | `bookingengine-front/src/view-layer/pages/Payment/` | Popup page, receives init data via postMessage |
| `useExternalPaymentSystem.ts` | `bookingengine-front/src/view-layer/hooks/` | Parent-side hook, opens popup and handles messages |
| `payment.ts` | `bookingengine-front/src/business-layer/utils/` | Constructs init props including apiKey from property model |

---

## Follow-up Investigation (2026-08-25, ~05:00-05:15 UTC)

### Answer to "why now": staging mapping Redis lost its data ~00:30-01:00 UTC Aug 25

The staging mapping service was NOT always empty. Evidence:

1. **It worked on July 7, 2026** - Slack thread in #infra (AMP-4274): a curl against
   `api.cloudbeds-stage.com/mapping/v1.0/mfd/property?id=1027740` returned 200 with correct
   staging island data.
2. **A rebuild is in progress right now.** The `/mapping/v1.0/stats` endpoint (which counts
   Redis hash entries) showed staging `property.by-id` climbing live:

   | UTC time | property.by-id |
   |----------|---------------|
   | 05:02:26 | 158,683 |
   | 05:05:xx | 159,922 |
   | 05:07:08 | 161,194 |
   | 05:11:40 | 165,995 |
   | 05:13:23 | 167,802 |
   | 05:15:12 | 169,706 |

   (~10-18 unique entries/sec; prod has 257,082.) Extrapolating the rebuild back to zero
   lands at roughly **00:30-01:00 UTC Aug 25 - exactly the reported failure onset**.
3. Individual lookups (177070, 1027740, 4193, 9553, etc.) still 404 because each property
   only reappears when its CDC event is replayed; bulk search returns `[]` for untouched ids.

### Corrections to the original doc

- **`mfd-ma-mapping-sync` is a red herring.** It is a MyAllocator Java service that syncs
  CDC events into MA MySQL (`cb_property_mapping`). It does NOT populate the mapping
  service. The mapping service (`cloudbeds/mapping-service`, deployed by
  `cloudbeds/argocd-mapping` to **stage-us1**, 2 web replicas + 1 Kafka-consumer deployment)
  populates its own Redis (external ElastiCache/Valkey, per `tf-mapping`) by consuming
  Confluent CDC topics `*.cdc.mfd.acessa.a_htl_property` etc. (`fromBeginning: true`,
  consumer group `mapping-service/006` - the versioned suffix exists to force full replays;
  last bumped June 30).
- **The Kong HTTPRoute migration (July 27-28 on stage-us1) did not break the route.**
  Health, stats, and prod lookups all serve correctly through it. The 404 is a data-level
  miss (empty body, HTTP 404 from the service itself).
- The "uptime ~3.8 days" was `os.uptime`; the web pod's *node process* uptime at 05:02 UTC
  was ~17.5h (restarted ~11:32 UTC Aug 24 - or a different replica answered).

### What flushed Redis (probable, unconfirmed)

The app never deletes keys (only `hset`), so the data loss was external - ElastiCache
node replacement/failover/eviction on the stage-us1 mapping cache. Corroborating: other
stage-us1 services alarmed in the same window (#stage_alarms: payments-configuration-service
error-rate spike triggered 00:02 UTC; payments-processing-service RDS connections >200 at
00:41 UTC), suggesting a broader stage-us1 infra event around midnight UTC. Confirming
requires AWS (`aws elasticache describe-events` - 14-day retention, check soon) or Datadog
(no live session was available during this follow-up). Precedent for consumer fragility:
Oct 2025 #mapping-service thread - stage consumer partitions blocked by an Avro parse error.

### Recovery

Self-healing: the Kafka consumer is replaying CDC history into Redis. No manual backfill
API exists. Property 177070 will resolve once its latest CDC event is replayed (position in
the topic unknown - could be near the end since it has recent activity). A poller is
watching `?id=177070` and stats every 5 minutes.

### Fix decision (2026-08-25, after review discussion)

An earlier draft of this section proposed a *static env-aware fallback* (stage falls back
to `hotels.cloudbeds-stage.com`). That was rejected on review: **a static fallback cannot
resolve islands.** The mapping service exists precisely because the property-to-island
assignment is not statically knowable - a stage fallback to the us1-stage host would have
fixed property 177070 (us1) in this incident but still broken 20714336047283 (us2),
because us1-stage PCS does not know us2-stage properties.

What survives that objection, and what the fix is:

- **The environment IS knowable even though the island is not.** `env` is a prop the
  integrator passes into `PaymentElement`, and the SDK already trusts it to pick which
  mapping service to call (`MappingServiceUrl` is env-keyed). The current fallback ignores
  that and sends a staging Bearer token (`payment_hash`) to production - a guess that is
  *always* wrong for non-prod and leaks staging credentials cross-environment. Removing it
  makes no assumption; it removes one.
- **Fail loudly instead of guessing.** When the mapping service fails and no
  integrator-supplied override exists, the SDK must surface a clear error ("cannot resolve
  property island URLs") through the existing `onError` path - not silently call the wrong
  environment and produce a misleading "Entity not found". Precedent: AMP-4275 made the
  identical change in amplify-common ("env-aware fallback + fail loud") after AMP-4274.
- **Prod keeps its existing fallback for now** (behavior-preserving; main-island prod is
  the common case and same-environment - it has masked short prod mapping outages before,
  e.g. May 2025). Flag in the PR for reviewers to decide whether prod should also fail loud.
- **The localStorage override stays** as the explicit escape hatch.
- **Follow-up (separate ticket): integrator-supplied baseUrl.** The booking engine popup
  never needed the mapping service - it is same-origin with a page that was already
  resolved by island-aware routing, so `window.location.origin` is the correct baseUrl by
  construction, and the main page already resolves URLs via `getExternalPaymentBaseUrl()`.
  Adding an optional `baseUrl`/`apiUrl` init prop lets consumers that already know their
  island pass it down; the mapping service remains the resolver for consumers that don't.

### Recommended actions

1. **Payment SDK fail-loud fix** - as specified above; chain prompt at
   `docs/prompts/psdk-mapping-fail-loud-2026-08-25-prompt.md` (creates the Jira ticket,
   implements, opens the PR).
2. **Escalate to mapping-service owners + infra** (#mapping-service, owner Emmanuel
   Rodriguez; tf-mapping datadog_team is property-and-staff): confirm what happened to the
   stage-us1 mapping ElastiCache ~00:00-01:00 UTC Aug 25, confirm consumer lag/replay ETA,
   and consider (a) persistence/replication for the stage cache or (b) a Datadog monitor on
   `/mapping/v1.0/stats` counts dropping (would have caught this instantly). Staging
   `org.by-id` is also suspicious: 2 vs prod 259,678.
3. **Immediate tester unblock:** the localStorage workaround above, until the replay
   reaches the tested properties. Remove the keys after testing.
