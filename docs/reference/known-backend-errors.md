# Known Backend Errors

A catalog of recurring backend error patterns, their root causes, and fixes. Consult this before deep-diving into a new error — it may already be documented.

Each entry follows the format: **error message**, **when it occurs**, **root cause**, **fix**.

---

## Entity Not Found Errors

### GuestReservation — missing main guest on payment

**Discovered:** 2026-05-21

**Error:**
```
Entity not found: CloudBeds\PropertyManagement\Reservation\Legacy\Booking\Models\GuestReservation
```

**When:** Adding a **processing** payment method (Terminal, Pay by Link, card) on a reservation's folio. "Record Only" methods (Cash) are not affected.

**Call chain:**
1. `PayerInformationServiceImpl::resolveFromReservation()`
2. `GuestService::findMainGuestInReservation()`
3. `GuestReservationService::findOneMainByReservationId(propertyId, reservationId)`
4. Queries `a_htl_additional_guests2booking` WHERE `booking_id = ? AND is_main_customer = 1`
5. No row → `NotFoundException` from `BasicReadOnlyRepository.php:305-315`

**Root cause:** The reservation exists but has no main guest record in the `a_htl_additional_guests2booking` junction table. The guest name may appear in the UI (from a different source), but the junction row that processing payments require is missing.

**Known triggers:**
- Reservations imported via channels/APIs that don't create the guest link
- Data sync issues where guest details are entered but not persisted (Jira RG-390)
- Guest record deletion without cascade

**Fix (data):** Re-save the guest from the reservation's Guest tab, or insert the missing row in `a_htl_additional_guests2booking` directly.

**Fix (code):** The payment flow should handle a missing main guest gracefully — return a user-facing error or fall back instead of throwing a raw entity exception.

**Prior art:** Slack `#tribe_payments` 2023-05-22, Jira RG-390, detailed investigation at `docs/investigations/guest-reservation-entity-not-found.md`.

---

### PropertyCurrency — missing currency on cash payment

**Discovered:** 2020-09-09 (Jira MC-611, fixed)

**Error:**
```
Entity not found: CloudBeds\MyFrontDesk\Currency\Models\PropertyCurrency
```

**When:** Adding a cash payment in local currency with multi-currency enabled.

**Root cause:** Property currency configuration missing or not loaded for the local currency.

**Prior art:** Jira MC-611 (closed/fixed).

---

### BookingRoom — deleted room on calendar notes

**Discovered:** 2026-05 (Jira RG-2819, fixed)

**Error:**
```
Entity not found: CloudBeds\PropertyManagement\Reservation\Legacy\Booking\Models\BookingRoom
```

**When:** Calendar fetches notes for a booking room that has been deleted.

**Root cause:** Calendar tries to fetch notes for deleted booking rooms, causing a desync. The fix should return an empty collection instead of throwing.

**Prior art:** Jira RG-2819 (closed).

---

## General Pattern: `Entity not found: <ClassName>`

All "Entity not found" errors originate from `BasicReadOnlyRepository::findOne()` at `mfd/vendor/cloudbeds/myfrontdesk-lib-oop-framework/src/Persistence/BasicReadOnlyRepository.php:305-315`.

**Diagnosis steps:**
1. Identify the entity class from the error message
2. Find the entity's `TABLE` constant to determine the DB table
3. Find the repository and service that call `findOne()` / `findOneById()` for that entity
4. Trace the caller to understand what triggered the lookup
5. Query the DB table to confirm the record is missing
6. Determine why the record is missing (sync issue, deletion, import bug)

**Key files:**
- Exception source: `BasicReadOnlyRepository.php:305-315`
- Entity definitions: `mfd/application/packages/property-management-*/src/Legacy/*/Models/`
- Repositories: `mfd/application/packages/property-management-*/src/Legacy/*/Repositories/`
