# PAYM-16745: Authorization Widget — Capture & Available Actions

## Context

From the June 11 meeting with Marcos, Cindy, and Vova. Business wants the authorization widget and saved cards delivered by **June 23rd** (July 4th deadline with weekend testing buffer). Terminal authorizations are deprioritized — the current approach of pulling authorizations from the credit card list is sufficient for now. The card-ID-based listing only breaks for terminal auths (non-stored cards), which aren't in scope.

## Decision: No New Authorization List Endpoint

The team agreed we do NOT need Vova's full "authorization list" endpoint from the payment processing service. Instead:

- Continue pulling authorization data from the existing credit card list (as already implemented)
- Vova will expose a **new REST endpoint for available actions** per payment ID (already exists as gRPC, needs REST wrapper + capture support)
- Frontend collects payment IDs from the credit card list, calls the new endpoint, gets back available actions per payment

This unblocks the authorization widget without waiting for a new data source.

## Frontend Tasks (mfd-folio, possibly mfd-core/common)

### 1. Auto-Update Authorization Widget After Payment

When a payment/authorization is added via the payments drawer, the authorization widget must refresh without a page reload. Close drawer → re-fetch credit card list → re-render authorizations.

**Status:** Already implemented, not yet merged.

### 2. Partial Capture Modal

When the user clicks "Capture" on an authorization, open a modal asking how much to capture. Replicates the legacy flow. The user can capture a partial amount (less than the full authorization).

**Status:** New work.

### 3. Call New REST Endpoint for Available Actions

Vova's new endpoint accepts a list of payment IDs and returns available actions per payment (capture, void, refund, etc.). Frontend workflow:

1. Collect payment IDs from credit card list (existing logic)
2. Call the available-actions endpoint with those IDs
3. Render action buttons based on the response

**Contract shape** (from Vova's proto walkthrough):

Request:
- `propertyId` — the property
- `paymentIds` — array of payment IDs

Response (per payment):
- `paymentId`
- `operations` — type of transaction (payment, refund, chargeback, adjustment — can be ignored for now)
- `actions[]` — array of available actions, each with:
  - `action` — action name (e.g. `refund`, `capture`, `void`)
  - `parameters` — map of parameters needed to execute the action

Default parameters included in every action: `currency`, `inventoryObjectId`, `inventoryObjectType`, `paymentId`, `paymentMethodCode`, `propertyId`.

For capture specifically: need to check what additional parameters are required beyond the defaults. Investigate how capture is currently implemented — look at `connectPaymentAd` with transaction type `capture`.

**Status:** Blocked on Vova's REST endpoint (gRPC exists, REST does not yet). Can code against the contract shape now.

### 4. Frontend Permission Filtering

The processing service doesn't know about MFD user permissions — it returns all technically available actions. Frontend needs to hide/disable actions the user doesn't have permission for.

**Status:** Lower priority. Backend still validates on action execution, so the worst case is the user sees a button, clicks it, and gets a permission error. Can come after initial delivery.

## Immediate Action Items (Pre-Endpoint)

- [ ] **Check auth token format** — Vova needs to know what token the frontend sends to services (expects GW/JWT from session). Look at how mfd-folio/mfd-core calls accounting or payments-configuration-service.
- [ ] **Investigate capture parameters** — Find the `connectPaymentAd` call with transaction type `capture`, document what parameters it sends. Report back to Vova if capture needs anything beyond the defaults.
- [ ] **Merge existing auto-update work** — Get the authorization widget refresh (no page reload) merged and into the next release window.

## Backend Tasks (Vova)

- [ ] Add capture to the payment processing service's available actions
- [ ] Expose REST endpoint wrapping the existing gRPC `getAvailableActions` endpoint
- [ ] Estimated delivery: mid next week (~June 18)

## Timeline

| Date | Milestone |
|------|-----------|
| June 16 (Mon) | Wellness day — Vova pivots to this work |
| ~June 18 (Wed) | Vova delivers REST endpoint |
| June 17–20 | Andrew codes against contract, merges existing work |
| June 23 (Mon) | **Deadline — full thing released** |

Release windows: 2 MFE releases next week, 3 the following week (but only the Monday window matters for the June 23 deadline). Hotfix path available if needed. Processing service releases don't require MFD release cycle.

## Repos

| Repo | Changes |
|------|---------|
| mfd-folio | Authorization widget refresh, partial capture modal, available-actions integration |
| mfd-core or mfd-common | Possibly minor shared changes (typical for payment features) |

## Related

- PAYM-16579 — Auth widget pre-pilot fixes (parent ticket)
- PAYM-15999 — Original authorization widget implementation
