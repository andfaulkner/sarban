# GuestReservation Entity Not Found on Add Payment

**Date:** 2026-05-21
**Environment:** Staging (cloudbeds-stage)
**Property:** 177070 (Home sweet home)
**Reservation:** 27335430 (Coby Sears)

## Error

```
Entity not found: CloudBeds\PropertyManagement\Reservation\Legacy\Booking\Models\GuestReservation
```

Occurs when adding a **processing** payment method (Terminal, Pay by Link, card) on the reservation folio. Cash ("Record Only") payments succeed.

## Root Cause

The reservation is missing its main guest record in the `a_htl_additional_guests2booking` junction table. The payment flow requires payer information for processing methods:

1. `PayerInformationServiceImpl::resolveFromReservation()`
2. `GuestService::findMainGuestInReservation()`
3. `GuestReservationService::findOneMainByReservationId(propertyId, reservationId)` (line ~125)
4. Queries `a_htl_additional_guests2booking` WHERE `booking_id = 27335430 AND is_main_customer = 1`
5. No row found -> `NotFoundException` thrown from `BasicReadOnlyRepository.php:305-315`

Cash payments skip the payer resolution pipeline entirely, which is why they succeed.

## Key Files

- **Entity:** `mfd/application/packages/property-management-reservation/src/Legacy/Booking/Models/GuestReservation.php`
- **Service:** `mfd/application/packages/property-management-reservation/src/Legacy/Booking/Services/GuestReservationService.php`
- **Repository:** `mfd/application/packages/property-management-reservation/src/Legacy/Booking/Repositories/GuestReservationRepository.php`
- **Exception source:** `mfd/vendor/cloudbeds/myfrontdesk-lib-oop-framework/src/Persistence/BasicReadOnlyRepository.php` (lines 305-315)

## DB Table

- **Table:** `a_htl_additional_guests2booking`
- **Key columns:** `property_id`, `booking_id`, `customer_id`, `is_main_customer`

## Prior Art

- **Slack:** 2023-05-22 thread in `#tribe_payments` — same error pattern, reservations arriving without guest details blocking payment collection
- **Jira:** RG-390 "BE reservation missing guest details" — investigated data sync issue where guest details were entered but not persisted
- **Related:** MC-611 — similar "Entity not found" pattern for PropertyCurrency during cash payment (different entity, same exception pattern)
- **Related:** RG-2819 — entity not found on calendar for deleted BookingRoom

## Possible Fixes

1. **Data fix:** Insert the missing row in `a_htl_additional_guests2booking` or re-save the guest via the Guest tab
2. **Code fix:** Payment flow should handle missing main guest gracefully — fall back or return a clear user-facing error instead of a raw exception
3. **Investigate source:** Determine how this reservation was created (Booking Engine, API, channel manager) to prevent recurrence
