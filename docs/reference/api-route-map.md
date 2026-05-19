# Cloudbeds MFD Ecosystem — API Route Map

Generated: 2026-05-18  
Source: All repositories in `repos/` directory

This document maps every API route across the Cloudbeds MFD ecosystem to its source repo and file, then maps where each route is called from (frontend, backend-to-backend, gRPC).

## Table of Contents

1. [API Route Definitions](#1-api-route-definitions)
   - [1.1 MFD Legacy API v1](#11-mfd-legacy-api-v1)
   - [1.2 MFD Public API v1.1](#12-mfd-public-api-v11)
   - [1.3 MFD Public API v1.2](#13-mfd-public-api-v12)
   - [1.4 MFD Public API v1.3](#14-mfd-public-api-v13)
   - [1.5 MFD Guest Profiles API](#15-mfd-guest-profiles-api)
   - [1.6 MFD Symfony API Routes](#16-mfd-symfony-api-routes)
   - [1.7 MFD Internal Connect Routes](#17-mfd-internal-connect-routes)
   - [1.8 MFD Other Routes](#18-mfd-other-routes)
   - [1.9 payments-configuration-service](#19-payments-configuration-service)
   - [1.10 accounting-service](#110-accounting-service)
   - [1.11 payment-element-api-service](#111-payment-element-api-service)
   - [1.12 payment-methods-service-php](#112-payment-methods-service-php)
   - [1.13 reporting-service](#113-reporting-service)
2. [Frontend → API Route Calls](#2-frontend--api-route-calls)
3. [Backend → Backend REST Calls](#3-backend--backend-rest-calls)
4. [gRPC Route Map](#4-grpc-route-map)
5. [Kafka Event Topics](#5-kafka-event-topics)

---

# 1. API Route Definitions

## 1.1 MFD Legacy API v1

Source: `repos/mfd/application/config/routes.php` — "Legacy API v1 Routes" section.

These are the original `api/` prefix routes served by CodeIgniter controllers under `application/controllers/api/`. They predate the versioned public API.

| Route | Controller File | Method |
|-------|----------------|--------|
| `api/hotels/near` | `application/controllers/api/ApiV1Hotels.php` | near |
| `api/hotels` | `application/controllers/api/ApiV1Hotels.php` | index |
| `api/hotels/details` | `application/controllers/api/ApiV1Hotels.php` | details |
| `api/hotels/(.+)` | `application/controllers/api/ApiV1Hotels.php` | $1 |
| `api/rooms/hotel` | `application/controllers/api/ApiV1Rooms.php` | hotel |
| `api/rooms` | `application/controllers/api/ApiV1Rooms.php` | index |
| `api/rooms/(:any)` | `application/controllers/api/ApiV1Rooms.php` | $1 |
| `api/rates` | `application/controllers/api/ApiV1Rates.php` | index |
| `api/crm/(:any)` | `application/controllers/api/ApiV1Crm.php` | $1 |
| `api/import/(:any)` | `application/controllers/api/ApiV1Import.php` | $1 |
| `api/pie/(:any)` | `application/controllers/api/ApiV1Pie.php` | $1 |
| `api/tests/(:any)` | `application/controllers/api/ApiV1Tests.php` | $1 |
| `api/accounting/(:any)` | `application/controllers/api/ApiV1Accounting.php` | $1 |
| `api/getDashboard` | `application/controllers/api/ApiV1Dashboard.php` | index |
| `api/getReservationArrivals` | `application/controllers/api/ApiV1Reservation.php` | arrivals |
| `api/getReservationInHouse` | `application/controllers/api/ApiV1Reservation.php` | in_house |
| `api/getReservation` | `application/controllers/api/ApiV1Reservation.php` | index |
| `api/getReservationDepartures` | `application/controllers/api/ApiV1Reservation.php` | departures |
| `api/getReservationAssignments` | `application/controllers/api/ApiV1Reservation.php` | assignments |
| `api/postReservationCheckIn` | `application/controllers/api/ApiV1Reservation.php` | checkin |
| `api/postReservationCheckOut` | `application/controllers/api/ApiV1Reservation.php` | checkout |
| `api/getReservationInvoiceInformation` | `application/controllers/api/ApiV1Reservation.php` | invoice |
| `api/getRoomsUnassigned` | `application/controllers/api/ApiV1Room.php` | unassigned |
| `api/postRoomAssign` | `application/controllers/api/ApiV1Room.php` | assign |
| `api/postRoomCheckIn` | `application/controllers/api/ApiV1Room.php` | checkin |
| `api/postRoomCheckOut` | `application/controllers/api/ApiV1Room.php` | checkout |
| `api/getGuest` | `application/controllers/api/ApiV1Guest.php` | index |
| `api/getGuestsByStatus` | `application/controllers/api/ApiV1Guest.php` | status |
| `api/getGuestList` | `application/controllers/api/ApiV1Guest.php` | list |
| `api/getGuestsModified` | `application/controllers/api/ApiV1Guest.php` | modified |
| `api/postGuestCreditCard` | `application/controllers/api/ApiV1Guest.php` | add_card |
| `api/getPaymentRecent` | `application/controllers/api/ApiV1Payment.php` | recent |
| `api/getPaymentList` | `application/controllers/api/ApiV1Payment.php` | list |
| `api/getRoomTypes` | `application/controllers/api/ApiV1Rooms.php` | room_types |
| `api/getHotelRoomTypes` | `application/controllers/api/ApiV1Rooms.php` | hotel_room_types |
| `api/getAvailableRoomTypes` | `application/controllers/api/ApiV1Rooms.php` | available_room_types |
| `api/postReservation` | `application/controllers/api/ApiV1ReservationController.php` | add |
| `api/getRate` | `application/controllers/api/ApiV1Rates.php` | get_rate |
| `api/getHotels` | `application/controllers/api/ApiV1Hotels.php` | list |
| `api/getHotelDetails` | `application/controllers/api/ApiV1Hotels.php` | hotel_details |
| `api/getDebug` | `application/controllers/api/ApiV1Debug.php` | get |
| `api/postDebug` | `application/controllers/api/ApiV1Debug.php` | post |
| `api/getPropertiesTrustYou` | `application/controllers/api/ApiV1Hotels.php` | trustyou |
| `api/postTrustYouAccount` | `application/controllers/api/ApiV1Hotels.php` | trustyou_acc |
| `api/EZOnboarding` | `application/controllers/EZOnboarding.php` | index |
| `api/EZOnboarding/(:any)` | `application/controllers/EZOnboarding.php` | $1 |

---

## 1.2 MFD Public API v1.1

Source: `repos/mfd/application/config/routes_api_v1_1.php`

| Route | Controller File | Method |
|-------|----------------|--------|
| `api/v1.1/oauth` | `application/controllers/identity/OAuth2/Authorize.php` | index |
| `api/v1.1/authorize` | `application/controllers/identity/OAuth2/Authorize.php` | index |
| `api/v1.1/device/authorize` | `application/controllers/identity/OAuth2/AuthorizeDevice.php` | index |
| `api/v1.1/access_token` | `application/controllers/api_v1_1/Token.php` | index |
| `api/v1.1/oauth/metadata` | `application/controllers/api_v1_1/metadata.php` | index |
| `api/v1.1/access_token_check` | `application/controllers/api_v1_1/access_token_check.php` | index |
| `api/v1.1/userinfo` | `application/controllers/api_v1_1/userinfo.php` | index |
| `api/v1.1/getDashboard` | `application/controllers/api_v1_1/api_dashboard.php` | index |
| `api/v1.1/getGuest` | `application/controllers/api_v1_1/api_guest.php` | index |
| `api/v1.1/getGuestsByStatus` | `application/controllers/api_v1_1/api_guest.php` | status |
| `api/v1.1/getGuestList` | `application/controllers/api_v1_1/api_guest.php` | list |
| `api/v1.1/getGuestsModified` | `application/controllers/api_v1_1/api_guest.php` | modified |
| `api/v1.1/getGuestsByFilter` | `application/controllers/api_v1_1/api_guest.php` | filter |
| `api/v1.1/postGuestCreditCard` | `application/controllers/api_v1_1/api_guest.php` | add_card |
| `api/v1.1/postGuestNote` | `application/controllers/api_v1_1/api_guest.php` | guest_note |
| `api/v1.1/getGuestNotes` | `application/controllers/api_v1_1/api_guest.php` | guest_notes |
| `api/v1.1/putGuestNote` | `application/controllers/api_v1_1/api_guest.php` | guest_note |
| `api/v1.1/deleteGuestNote` | `application/controllers/api_v1_1/api_guest.php` | guest_note |
| `api/v1.1/postGuestDocument` | `application/controllers/api_v1_1/api_guest.php` | post_guest_document |
| `api/v1.1/putGuest` | `application/controllers/api_v1_1/api_guest.php` | guest |
| `api/v1.1/postGuest` | `application/controllers/api_v1_1/api_guest.php` | guest |
| `api/v1.1/postGuestsToRoom` | `application/controllers/api_v1_1/api_guest.php` | guests_to_room |
| `api/v1.1/postGuestPhoto` | `application/controllers/api_v1_1/api_guest.php` | guest_photo |
| `api/v1.1/getHotels` | `application/controllers/api_v1_1/hotels.php` | list |
| `api/v1.1/getHotelDetails` | `application/controllers/api_v1_1/hotels.php` | hotel_details |
| `api/v1.1/postFile` | `application/controllers/api_v1_1/hotels.php` | post_hotel_document |
| `api/v1.1/getFiles` | `application/controllers/api_v1_1/hotels.php` | list_hotel_documents |
| `api/v1.1/getPaymentRecent` | `application/controllers/api_v1_1/api_payment.php` | recent |
| `api/v1.1/getPaymentList` | `application/controllers/api_v1_1/api_payment.php` | list |
| `api/v1.1/getTransactions` | `application/controllers/api_v1_1/api_payment.php` | list |
| `api/v1.1/postPayment` | `application/controllers/api_v1_1/api_payment.php` | payment |
| `api/v1.1/postCharge` | `application/controllers/api_v1_1/payments/PostCharge.php` | handle |
| `api/v1.1/postCustomPaymentMethod` | `application/controllers/api_v1_1/api_payment.php` | custom_payment_method |
| `api/v1.1/getPaymentMethods` | `application/controllers/api_v1_1/api_payment.php` | payment_methods |
| `api/v1.1/getPayments` | `application/controllers/api_v1_1/api_payment.php` | payments |
| `api/v1.1/postVoidPayment` | `application/controllers/api_v1_1/api_payment.php` | void_payment |
| `api/v1.1/getTerminalSettings` | `application/controllers/api_v1_1/api_payment.php` | get_terminal_settings |
| `api/v1.1/createPayment` | `application/controllers/api_v1_1/api_payment.php` | create_payment |
| `api/v1.1/getPayment` | `application/controllers/api_v1_1/api_payment.php` | get_payment |
| `api/v1.1/postCreditCard` | `application/controllers/api_v1_1/payments/PostCreditCard.php` | handle |
| `api/v1.1/getRate` | `application/controllers/api_v1_1/rates/GetRate.php` | handle |
| `api/v1.1/getRatePlans` | `application/controllers/api_v1_1/rates/GetRatePlans.php` | handle |
| `api/v1.1/getRateJobs` | `application/controllers/api_v1_1/rates/GetRateJobs.php` | handle |
| `api/v1.1/putRate` | `application/controllers/api_v1_1/rates/PutRate.php` | handle |
| `api/v1.1/patchRate` | `application/controllers/api_v1_1/rates/PatchRate.php` | handle |
| `api/v1.1/getAppPropertySettings` | `application/controllers/api_v1_1/app_property_settings/GetAppPropertySettings.php` | handle |
| `api/v1.1/postAppPropertySettings` | `application/controllers/api_v1_1/app_property_settings/PostAppPropertySetting.php` | handle |
| `api/v1.1/postBulkAppPropertySettings` | `application/controllers/api_v1_1/app_property_settings/PostAppPropertySetting.php` | handleBulk |
| `api/v1.1/putAppPropertySettings` | `application/controllers/api_v1_1/app_property_settings/PutAppPropertySetting.php` | handle |
| `api/v1.1/deleteAppPropertySettings` | `application/controllers/api_v1_1/app_property_settings/DeleteAppPropertySetting.php` | handle |
| `api/v1.1/getAllotmentBlocks` | `application/controllers/api_v1_1/allotment_blocks/GetAllotmentBlocks.php` | handle |
| `api/v1.1/createAllotmentBlock` | `application/controllers/api_v1_1/allotment_blocks/CreateAllotmentBlock.php` | handle |
| `api/v1.1/updateAllotmentBlock` | `application/controllers/api_v1_1/allotment_blocks/UpdateAllotmentBlock.php` | handle |
| `api/v1.1/getReservationArrivals` | `application/controllers/api_v1_1/api_reservation.php` | arrivals |
| `api/v1.1/getReservationInHouse` | `application/controllers/api_v1_1/api_reservation.php` | in_house |
| `api/v1.1/getReservation` | `application/controllers/api_v1_1/api_reservation.php` | index |
| `api/v1.1/getReservationDepartures` | `application/controllers/api_v1_1/api_reservation.php` | departures |
| `api/v1.1/getReservationAssignments` | `application/controllers/api_v1_1/api_reservation.php` | assignments |
| `api/v1.1/postReservation` | `application/controllers/api_v1_1/api_reservation.php` | add |
| `api/v1.1/putReservation` | `application/controllers/api_v1_1/api_reservation.php` | reservation |
| `api/v1.1/postReservationCheckIn` | `application/controllers/api_v1_1/api_reservation.php` | checkin |
| `api/v1.1/postReservationCheckOut` | `application/controllers/api_v1_1/api_reservation.php` | checkout |
| `api/v1.1/postReservationDocument` | `application/controllers/api_v1_1/api_reservation.php` | post_reservation_document |
| `api/v1.1/getReservations` | `application/controllers/api_v1_1/api_reservation.php` | reservations |
| `api/v1.1/getReservationsRMS` | `application/controllers/api_v1_1/api_reservation.php` | reservations_rms |
| `api/v1.1/getReservationsWithRateDetails` | `application/controllers/api_v1_1/api_reservation.php` | reservations_rms |
| `api/v1.1/getReservationInvoiceInformation` | `application/controllers/api_v1_1/api_reservation.php` | invoice |
| `api/v1.1/invoice` | `application/controllers/api_v1_1/api_invoice.php` | invoice |
| `api/v1.1/postInvoicePdf` | `application/controllers/api_v1_1/api_invoice.php` | invoice_pdf |
| `api/v1.1/postReservationNote` | `application/controllers/api_v1_1/api_reservation.php` | reservation_note |
| `api/v1.1/getReservationNotes` | `application/controllers/api_v1_1/api_reservation.php` | reservation_notes |
| `api/v1.1/putReservationNote` | `application/controllers/api_v1_1/api_reservation.php` | reservation_note |
| `api/v1.1/deleteReservationNote` | `application/controllers/api_v1_1/api_reservation.php` | reservation_note |
| `api/v1.1/putReservationDetails` | `application/controllers/api_v1_1/api_reservation.php` | put_reservation_details |
| `api/v1.1/getSources` | `application/controllers/api_v1_1/api_reservation.php` | sources |
| `api/v1.1/postHousekeepingStatus` | `application/controllers/api_v1_1/api_house_keeping.php` | housekeeping_status |
| `api/v1.1/getHousekeepingStatus` | `application/controllers/api_v1_1/api_house_keeping.php` | housekeeping_status |
| `api/v1.1/getHousekeepers` | `application/controllers/api_v1_1/api_house_keeping.php` | housekeepers |
| `api/v1.1/postHousekeeper` | `application/controllers/api_v1_1/api_house_keeping.php` | housekeeper |
| `api/v1.1/putHousekeeper` | `application/controllers/api_v1_1/api_house_keeping.php` | housekeeper |
| `api/v1.1/postHousekeepingAssignment` | `application/controllers/api_v1_1/api_house_keeping.php` | housekeeping_assignment |
| `api/v1.1/getRoomsUnassigned` | `application/controllers/api_v1_1/rooms.php` | unassigned |
| `api/v1.1/postRoomAssign` | `application/controllers/api_v1_1/api_room.php` | assign |
| `api/v1.1/getRoomTypes` | `application/controllers/api_v1_1/rooms.php` | room_types |
| `api/v1.1/getHotelRoomTypes` | `application/controllers/api_v1_1/rooms.php` | hotel_room_types |
| `api/v1.1/getAvailableRoomTypes` | `application/controllers/api_v1_1/rooms.php` | available_room_types |
| `api/v1.1/postRoomCheckIn` | `application/controllers/api_v1_1/api_room.php` | checkin |
| `api/v1.1/postRoomCheckOut` | `application/controllers/api_v1_1/api_room.php` | checkout |
| `api/v1.1/getRoomsFeesAndTaxes` | `application/controllers/api_v1_1/api_room.php` | fees_taxes |
| `api/v1.1/getReservationRoomDetails` | `application/controllers/api_v1_1/api_room.php` | get_reservation_room_details |
| `api/v1.1/getRooms` | `application/controllers/api_v1_1/rooms.php` | all_rooms |
| `api/v1.1/getRoomBlocks` | `application/controllers/api_v1_1/api_roomblocks.php` | index |
| `api/v1.1/deleteRoomBlock` | `application/controllers/api_v1_1/api_roomblocks.php` | delete_roomblock |
| `api/v1.1/postRoomBlock` | `application/controllers/api_v1_1/api_roomblocks.php` | index |
| `api/v1.1/putRoomBlock` | `application/controllers/api_v1_1/api_roomblocks.php` | index |
| `api/v1.1/getCustomFields` | `application/controllers/api_v1_1/api_custom_field.php` | custom_field |
| `api/v1.1/postCustomField` | `application/controllers/api_v1_1/api_custom_field.php` | post_custom_field |
| `api/v1.1/getItem` | `application/controllers/api_v1_1/api_item.php` | item |
| `api/v1.1/putItem` | `application/controllers/api_v1_1/api_item.php` | item_to_inventory |
| `api/v1.1/putItemToInventory` | `application/controllers/api_v1_1/api_item.php` | item_to_inventory |
| `api/v1.1/getItems` | `application/controllers/api_v1_1/api_item.php` | items |
| `api/v1.1/postItems` | `application/controllers/api_v1_1/api_item.php` | items_to_inventory |
| `api/v1.1/postItemsToInventory` | `application/controllers/api_v1_1/api_item.php` | items_to_inventory |
| `api/v1.1/postItemCategory` | `application/controllers/api_v1_1/api_item.php` | item_category |
| `api/v1.1/getItemCategories` | `application/controllers/api_v1_1/api_item.php` | item_categories |
| `api/v1.1/postItemToReservation` | `application/controllers/api_v1_1/api_item.php` | item_to_reservation |
| `api/v1.1/postItem` | `application/controllers/api_v1_1/api_item.php` | item |
| `api/v1.1/postCustomItemsToReservation` | `application/controllers/api_v1_1/api_item.php` | post_custom_item |
| `api/v1.1/postCustomItem` | `application/controllers/api_v1_1/api_item.php` | post_custom_item |
| `api/v1.1/appendCustomItem` | `application/controllers/api_v1_1/api_item.php` | append_custom_item |
| `api/v1.1/deleteItemFromReservation` | `application/controllers/api_v1_1/api_item.php` | delete_item_from_reservation |
| `api/v1.1/postVoidItem` | `application/controllers/api_v1_1/api_item.php` | void_item |
| `api/v1.1/getAdjustments` | `application/controllers/api_v1_1/api_adjustment.php` | adjustments |
| `api/v1.1/getAdjustment` | `application/controllers/api_v1_1/api_adjustment.php` | adjustment |
| `api/v1.1/deleteAdjustment` | `application/controllers/api_v1_1/api_adjustment.php` | delete_adjustment |
| `api/v1.1/postAdjustment` | `application/controllers/api_v1_1/api_adjustment.php` | post_adjustment |
| `api/v1.1/getHouseAccountList` | `application/controllers/api_v1_1/api_house_account.php` | list_all |
| `api/v1.1/getHouseAccountDetails` | `application/controllers/api_v1_1/api_house_account.php` | account_details |
| `api/v1.1/postNewHouseAccount` | `application/controllers/api_v1_1/api_house_account.php` | add_account |
| `api/v1.1/putHouseAccountStatus` | `application/controllers/api_v1_1/api_house_account.php` | change_status |
| `api/v1.1/getAppStatus` | `application/controllers/api_v1_1/api_integration.php` | status |
| `api/v1.1/postAppStatus` | `application/controllers/api_v1_1/api_integration.php` | status |
| `api/v1.1/getAppState` | `application/controllers/api_v1_1/api_integration.php` | state |
| `api/v1.1/postAppState` | `application/controllers/api_v1_1/api_integration.php` | state |
| `api/v1.1/postAppStateInternal` | `application/controllers/api_v1_1/api_integration.php` | state_internal |
| `api/v1.1/getAppStateInternal` | `application/controllers/api_v1_1/api_integration.php` | state_internal |
| `api/v1.1/postGovernmentReceipt` | `application/controllers/api_v1_1/api_integration.php` | government_receipt |
| `api/v1.1/getAppSettings` | `application/controllers/api_v1_1/api_integration.php` | settings |
| `api/v1.1/postAppSettings` | `application/controllers/api_v1_1/api_integration.php` | settings |
| `api/v1.1/postConnectInternal` | `application/controllers/api_v1_1/api_integration.php` | connect_internal |
| `api/v1.1/postAppError` | `application/controllers/api_v1_1/api_integration.php` | submitAppError |
| `api/v1.1/getCurrencySettings` | `application/controllers/api_v1_1/api_currency.php` | settings |
| `api/v1.1/getPackages` | `application/controllers/api_v1_1/api_package.php` | packages |
| `api/v1.1/getPackageNames` | `application/controllers/api_v1_1/api_package.php` | packageNames |
| `api/v1.1/getWebhooks` | `application/controllers/api_v1_1/api_webhook.php` | webhook |
| `api/v1.1/postWebhook` | `application/controllers/api_v1_1/api_webhook.php` | webhook |
| `api/v1.1/deleteWebhook` | `application/controllers/api_v1_1/api_webhook.php` | webhook |
| `api/v1.1/getUsers` | `application/controllers/api_v1_1/ApiV11Users.php` | index |
| `api/v1.1/getEmailTemplates` | `application/controllers/api_v1_1/api_email.php` | email_templates |
| `api/v1.1/postEmailTemplate` | `application/controllers/api_v1_1/api_email.php` | email_template |
| `api/v1.1/getEmailSchedule` | `application/controllers/api_v1_1/api_email.php` | email_schedule |
| `api/v1.1/postEmailSchedule` | `application/controllers/api_v1_1/api_email.php` | email_schedule |
| `api/v1.1/getTaxesAndFees` | `application/controllers/api_v1_1/api_taxes_and_fees.php` | index |
| `api/v1.1/getGroups` | `application/controllers/api_v1_1/groups/GetGroups.php` | handle |
| `api/v1.1/putGroup` | `application/controllers/api_v1_1/groups/PutGroup.php` | handle |
| `api/v1.1/patchGroup` | `application/controllers/api_v1_1/groups/PatchGroup.php` | handle |
| `api/v1.1/postGroupNote` | `application/controllers/api_v1_1/groups/PostGroupNote.php` | handle |
| `api/v1.1/getGroupNotes` | `application/controllers/api_v1_1/groups/GetGroupNotes.php` | handle |

---

## 1.3 MFD Public API v1.2

Source: `repos/mfd/application/config/routes_api_v1_2.php`

All v1.1 routes are available in v1.2 at the `api/v1.2/` prefix. The following routes are added in v1.2:

| Route | Controller File | Method |
|-------|----------------|--------|
| `api/v1.2/getPendingTransactions` | `application/controllers/api_v1_1/api_payment.php` | list_pending |
| `api/v1.2/getPaymentsCapabilities` | `application/controllers/api_v1_1/api_payment.php` | get_payments_capabilities |
| `api/v1.2/deleteAllotmentBlock` | `application/controllers/api_v1_1/allotment_blocks/DeleteAllotmentBlock.php` | handle |
| `api/v1.2/asyncCreateAllotmentBlock` | `application/controllers/api_v1_1/allotment_blocks/AsyncCreateAllotmentBlock.php` | handle |
| `api/v1.2/getAsyncApiJobs` | `application/controllers/api_v1_1/rates/getAsyncApiJobs.php` | handle |
| `api/v1.2/listAllotmentBlockNotes` | `application/controllers/api_v1_1/allotment_blocks/notes/ListAllotmentBlockNotes.php` | handle |
| `api/v1.2/createAllotmentBlockNotes` | `application/controllers/api_v1_1/allotment_blocks/notes/CreateAllotmentBlockNote.php` | handle |
| `api/v1.2/updateAllotmentBlockNotes` | `application/controllers/api_v1_1/allotment_blocks/notes/UpdateAllotmentBlockNote.php` | handle |
| `api/v1.2/getInvoice` | `application/controllers/api_v1_1/invoices/GetInvoice.php` | handle |
| `api/v1.2/patchInvoice` | `application/controllers/api_v1_1/invoices/PatchInvoice.php` | handle |
| `api/v1.2/postRoomType` | `application/controllers/api_v1_1/api_room.php` | postRoomType |

---

## 1.4 MFD Public API v1.3

Source: `repos/mfd/application/config/routes_api_v1_3.php`

All v1.2 routes are available in v1.3 at the `api/v1.3/` prefix, with the following changes:

**Routes removed in v1.3 (present in v1.2, absent in v1.3):**

| Route removed |
|--------------|
| `api/v1.3/getAdjustments` |
| `api/v1.3/getAdjustment` |
| `api/v1.3/getPayments` |

All other v1.2 routes exist in v1.3 with the prefix changed from `api/v1.2/` to `api/v1.3/` and the same controller mappings.

---

## 1.5 MFD Guest Profiles API

Source: `repos/mfd/application/config/routes_guest_profiles.php`

| Route | Controller File | Method |
|-------|----------------|--------|
| `guest-profiles/v1/profiles` | `application/controllers/guest_profiles/ProfileController.php` | index |
| `guest-profiles/v1/profiles/(:num)` | `application/controllers/guest_profiles/ProfileController.php` | profile/$1 |
| `guest-profiles/v1/profiles/(:num)/stats` | `application/controllers/guest_profiles/ProfileController.php` | stats/$1 |
| `guest-profiles/v1/profiles/(:num)/sources` | `application/controllers/guest_profiles/ProfileController.php` | sources/$1 |
| `guest-profiles/v1/profiles/filters` | `application/controllers/guest_profiles/Profile/FilterController.php` | index |
| `guest-profiles/v1/profiles/filters/statuses` | `application/controllers/guest_profiles/Profile/FilterController.php` | statuses |
| `guest-profiles/v1/profiles/(:num)/notes` | `application/controllers/guest_profiles/Profile/NoteController.php` | index/$1 |
| `guest-profiles/v1/profiles/(:num)/notes/(:num)` | `application/controllers/guest_profiles/Profile/NoteController.php` | note/$1/$2 |
| `guest-profiles/v1/profiles/(:num)/notes/(:num)/archive` | `application/controllers/guest_profiles/Profile/NoteController.php` | archive/$1/$2 |
| `guest-profiles/v1/profiles/(:num)/notes/(:num)/restore` | `application/controllers/guest_profiles/Profile/NoteController.php` | restore/$1/$2 |
| `guest-profiles/v1/profiles/(:num)/custom-fields` | `application/controllers/guest_profiles/Profile/CustomFieldController.php` | index/$1 |
| `guest-profiles/v1/profiles/(:num)/documents` | `application/controllers/guest_profiles/Profile/DocumentController.php` | index/$1 |
| `guest-profiles/v1/profiles/(:num)/documents/(:num)` | `application/controllers/guest_profiles/Profile/DocumentController.php` | document/$1/$2 |
| `guest-profiles/v1/profiles/(:num)/reservations` | `application/controllers/guest_profiles/Profile/ReservationController.php` | index/$1 |
| `guest-profiles/v1/profiles/(:num)/pii-field` | `application/controllers/guest_profiles/ProfileController.php` | profile_pii_field/$1 |
| `guest-profiles/v1/profiles/(:num)/photo` | `application/controllers/guest_profiles/ProfileController.php` | photo/$1 |
| `guest-profiles/v1/profiles/(:num)/anonymize` | `application/controllers/guest_profiles/ProfileController.php` | anonymize/$1 |
| `guest-profiles/v1/profiles/(:num)/merged-profiles` | `application/controllers/guest_profiles/Profile/MergedProfileController.php` | index/$1 |
| `guest-profiles/v1/merges` | `application/controllers/guest_profiles/MergeController.php` | index |
| `guest-profiles/v1/merges/(:num)/unmerge` | `application/controllers/guest_profiles/MergeController.php` | unmerge/$1 |
| `guest-profiles/v1/merges/suggested` | `application/controllers/guest_profiles/MergeController.php` | suggested |
## 1.6 MFD Symfony API Routes

All routes are served via `symfony-flex/`. Controllers live under `symfony-flex/src/PublicAPI/`. The source file path pattern is `mfd/symfony-flex/src/PublicAPI/{Domain}/Controller/{ControllerName}.php`.

| HTTP Method | Route Path | Controller Class | Source File |
|-------------|-----------|-----------------|-------------|
| GET | `addons/v1/addons` | AddonController | `mfd/symfony-flex/src/PublicAPI/Addons/Controller/AddonController.php` |
| GET | `age-policy/v1/policies` | AgePolicyController | `mfd/symfony-flex/src/PublicAPI/AgePolicy/Controller/AgePolicyController.php` |
| POST | `age-policy/v1/policies` | AgePolicyController | `mfd/symfony-flex/src/PublicAPI/AgePolicy/Controller/AgePolicyController.php` |
| PUT | `age-policy/v1/policies/{id}` | AgePolicyController | `mfd/symfony-flex/src/PublicAPI/AgePolicy/Controller/AgePolicyController.php` |
| PATCH | `age-policy/v1/policies/{id}` | AgePolicyController | `mfd/symfony-flex/src/PublicAPI/AgePolicy/Controller/AgePolicyController.php` |
| POST | `age-policy/v1/pricing` | AgePolicyPricingController | `mfd/symfony-flex/src/PublicAPI/AgePolicy/Controller/AgePolicyPricingController.php` |
| GET | `age-policy/v1/rates/{id}/pricing` | AgePolicyPricingController | `mfd/symfony-flex/src/PublicAPI/AgePolicy/Controller/AgePolicyPricingController.php` |
| POST | `age-policy/v1/rates/{id}/pricing` | AgePolicyPricingController | `mfd/symfony-flex/src/PublicAPI/AgePolicy/Controller/AgePolicyPricingController.php` |
| DELETE | `age-policy/v1/rates/{id}/pricing` | AgePolicyPricingController | `mfd/symfony-flex/src/PublicAPI/AgePolicy/Controller/AgePolicyPricingController.php` |
| GET | `allotment-block/v1/block/{allotmentBlockId}/releases` | AllotmentBlockReleaseController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockReleaseController.php` |
| POST | `allotment-block/v1/block/{allotmentBlockId}/releases` | AllotmentBlockReleaseController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockReleaseController.php` |
| POST | `allotment-block/v1/block/{allotmentBlockId}/releases/bulk` | AllotmentBlockReleaseController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockReleaseController.php` |
| PATCH | `allotment-block/v1/block/{allotmentBlockId}/releases/bulk` | AllotmentBlockReleaseController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockReleaseController.php` |
| PATCH | `allotment-block/v1/block/{allotmentBlockId}/releases/{id}` | AllotmentBlockReleaseController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockReleaseController.php` |
| DELETE | `allotment-block/v1/block/{allotmentBlockId}/releases/{id}` | AllotmentBlockReleaseController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockReleaseController.php` |
| GET | `allotment-block/v1/block/{allotmentBlockId}/auto-release-schedules` | AllotmentBlockAutoReleaseScheduleController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockAutoReleaseScheduleController.php` |
| POST | `allotment-block/v1/block/{allotmentBlockId}/auto-release-schedules` | AllotmentBlockAutoReleaseScheduleController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockAutoReleaseScheduleController.php` |
| POST | `allotment-block/v1/block/{allotmentBlockId}/auto-release-schedules/bulk` | AllotmentBlockAutoReleaseScheduleController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockAutoReleaseScheduleController.php` |
| PATCH | `allotment-block/v1/block/{allotmentBlockId}/auto-release-schedules/bulk` | AllotmentBlockAutoReleaseScheduleController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockAutoReleaseScheduleController.php` |
| PUT | `allotment-block/v1/block/{allotmentBlockId}/auto-release-schedules/sync` | AllotmentBlockAutoReleaseScheduleController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockAutoReleaseScheduleController.php` |
| PATCH | `allotment-block/v1/block/{allotmentBlockId}/auto-release-schedules/{id}` | AllotmentBlockAutoReleaseScheduleController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockAutoReleaseScheduleController.php` |
| DELETE | `allotment-block/v1/block/{allotmentBlockId}/auto-release-schedules/{id}` | AllotmentBlockAutoReleaseScheduleController | `mfd/symfony-flex/src/PublicAPI/AllotmentBlock/Controller/AllotmentBlockAutoReleaseScheduleController.php` |
| GET | `amenities/v1/catalogs/amenities` | AmenityCatalogController | `mfd/symfony-flex/src/PublicAPI/Amenities/Controller/AmenityCatalogController.php` |
| GET | `amenities/v1/catalogs/categories` | AmenityCatalogController | `mfd/symfony-flex/src/PublicAPI/Amenities/Controller/AmenityCatalogController.php` |
| GET | `amenities/v1/properties/{propertyId}/amenities` | PropertyAmenityController | `mfd/symfony-flex/src/PublicAPI/Amenities/Controller/PropertyAmenityController.php` |
| PUT | `amenities/v1/properties/{propertyId}/amenities` | PropertyAmenityController | `mfd/symfony-flex/src/PublicAPI/Amenities/Controller/PropertyAmenityController.php` |
| GET | `amenities/v1/properties/{propertyId}/room-amenities` | RoomAmenityController | `mfd/symfony-flex/src/PublicAPI/Amenities/Controller/RoomAmenityController.php` |
| PUT | `amenities/v1/properties/{propertyId}/room-amenities` | RoomAmenityController | `mfd/symfony-flex/src/PublicAPI/Amenities/Controller/RoomAmenityController.php` |
| PUT | `amenities/v1/properties/{propertyId}/rooms/{roomId}/amenities` | RoomAmenityController | `mfd/symfony-flex/src/PublicAPI/Amenities/Controller/RoomAmenityController.php` |
| GET | `amenities/v1/properties/{propertyId}/rooms/{roomId}/amenities` | RoomAmenityController | `mfd/symfony-flex/src/PublicAPI/Amenities/Controller/RoomAmenityController.php` |
| DELETE | `amenities/v1/properties/{propertyId}/rooms/{roomId}/custom-amenities` | RoomAmenityController | `mfd/symfony-flex/src/PublicAPI/Amenities/Controller/RoomAmenityController.php` |
| POST | `check/v1checks` | CheckController | `mfd/symfony-flex/src/PublicAPI/Check/Controller/CheckController.php` |
| POST | `distribution/v1/myallocator/proxy` | MyallocatorProxyController | `mfd/symfony-flex/src/PublicAPI/Distribution/Controller/MyallocatorProxyController.php` |
| GET | `distribution/v1/settings` | DistributionSettingsController | `mfd/symfony-flex/src/PublicAPI/Distribution/Controller/DistributionSettingsController.php` |
| PATCH | `distribution/v1/settings` | DistributionSettingsController | `mfd/symfony-flex/src/PublicAPI/Distribution/Controller/DistributionSettingsController.php` |
| GET | `doorlock/v1/keys/{propertyId}` | DoorLockKeyController | `mfd/symfony-flex/src/PublicAPI/Doorlock/Controller/DoorLockKeyController.php` |
| POST | `doorlock/v1/keys` | DoorLockKeyController | `mfd/symfony-flex/src/PublicAPI/Doorlock/Controller/DoorLockKeyController.php` |
| PATCH | `doorlock/v1/keys/{id}` | DoorLockKeyController | `mfd/symfony-flex/src/PublicAPI/Doorlock/Controller/DoorLockKeyController.php` |
| DELETE | `doorlock/v1/keys/{id}` | DoorLockKeyController | `mfd/symfony-flex/src/PublicAPI/Doorlock/Controller/DoorLockKeyController.php` |
| DELETE | `doorlock/v1/keys` | DoorLockKeyController | `mfd/symfony-flex/src/PublicAPI/Doorlock/Controller/DoorLockKeyController.php` |
| GET | `doorlock/v1/settings/{propertyId}` | DoorLockSettingsController | `mfd/symfony-flex/src/PublicAPI/Doorlock/Controller/DoorLockSettingsController.php` |
| PUT | `doorlock/v1/settings/{propertyId}` | DoorLockSettingsController | `mfd/symfony-flex/src/PublicAPI/Doorlock/Controller/DoorLockSettingsController.php` |
| DELETE | `doorlock/v1/settings/{propertyId}` | DoorLockSettingsController | `mfd/symfony-flex/src/PublicAPI/Doorlock/Controller/DoorLockSettingsController.php` |
| GET | `events/v2/events` | EventController | `mfd/symfony-flex/src/PublicAPI/Events/Controller/EventController.php` |
| POST | `events/v2/events` | EventController | `mfd/symfony-flex/src/PublicAPI/Events/Controller/EventController.php` |
| GET | `events/v2/events/{eventId}` | EventController | `mfd/symfony-flex/src/PublicAPI/Events/Controller/EventController.php` |
| PATCH | `events/v2/events/{eventId}` | EventController | `mfd/symfony-flex/src/PublicAPI/Events/Controller/EventController.php` |
| DELETE | `events/v2/events/{eventId}` | EventController | `mfd/symfony-flex/src/PublicAPI/Events/Controller/EventController.php` |
| GET | `events/v2/events/{eventId}/notes` | EventNoteController | `mfd/symfony-flex/src/PublicAPI/Events/Controller/EventNoteController.php` |
| POST | `events/v2/events/{eventId}/notes` | EventNoteController | `mfd/symfony-flex/src/PublicAPI/Events/Controller/EventNoteController.php` |
| PATCH | `events/v2/events/{eventId}/notes/{noteId}` | EventNoteController | `mfd/symfony-flex/src/PublicAPI/Events/Controller/EventNoteController.php` |
| GET | `example/v1/pagination/offset` | PaginationController | `mfd/symfony-flex/src/PublicAPI/Example/Controller/PaginationController.php` |
| POST | `example/v1/pagination/cursor` | PaginationController | `mfd/symfony-flex/src/PublicAPI/Example/Controller/PaginationController.php` |
| GET | `example/v1/pagination/{id}` | PaginationController | `mfd/symfony-flex/src/PublicAPI/Example/Controller/PaginationController.php` |
| POST | `example/v1/sql-filter-debug/complex` | SQLFilterDebugController | `mfd/symfony-flex/src/PublicAPI/Example/Controller/SQLFilterDebugController.php` |
| GET | `example/v1/sql-filter-debug/simple` | SQLFilterDebugController | `mfd/symfony-flex/src/PublicAPI/Example/Controller/SQLFilterDebugController.php` |
| GET | `example/v1/header` | HeaderController | `mfd/symfony-flex/src/PublicAPI/Example/Controller/HeaderController.php` |
| GET | `example/v1/path/property/{propertyId}` | PathController | `mfd/symfony-flex/src/PublicAPI/Example/Controller/PathController.php` |
| GET | `example/v1/path/organization/{organizationId}` | PathController | `mfd/symfony-flex/src/PublicAPI/Example/Controller/PathController.php` |
| POST | `example/v1/feature-flag/evaluation` | FeatureFlagController | `mfd/symfony-flex/src/PublicAPI/Example/Controller/FeatureFlagController.php` |
| GET | `example/v1/translation` | TranslationController | `mfd/symfony-flex/src/PublicAPI/Example/Controller/TranslationController.php` |
| GET | `hotel-search/v1/properties` | HotelSearchController | `mfd/symfony-flex/src/PublicAPI/HotelSearch/Controller/HotelSearchController.php` |
| GET | `hotel-search/v1/availability` | HotelSearchController | `mfd/symfony-flex/src/PublicAPI/HotelSearch/Controller/HotelSearchController.php` |
| GET | `housekeeping/v1/inspections/{propertyId}` | InspectionsController | `mfd/symfony-flex/src/PublicAPI/Housekeeping/Controller/InspectionsController.php` |
| POST | `import/v1/tasks` | ImportTaskController | `mfd/symfony-flex/src/PublicAPI/Import/Controller/ImportTaskController.php` |
| GET | `import/v1/tasks` | ImportTaskController | `mfd/symfony-flex/src/PublicAPI/Import/Controller/ImportTaskController.php` |
| GET | `import/v1/tasks/{taskId}` | ImportTaskController | `mfd/symfony-flex/src/PublicAPI/Import/Controller/ImportTaskController.php` |
| POST | `import/v1/tasks/{taskId}` | ImportTaskController | `mfd/symfony-flex/src/PublicAPI/Import/Controller/ImportTaskController.php` |
| GET | `import/v1/tasks/{taskId}/records` | ImportTaskController | `mfd/symfony-flex/src/PublicAPI/Import/Controller/ImportTaskController.php` |
| POST | `import/v1/tasks/{taskId}/reprocess` | ImportTaskController | `mfd/symfony-flex/src/PublicAPI/Import/Controller/ImportTaskController.php` |
| POST | `import/v1/tasks/{taskId}/toggle-processing` | ImportTaskController | `mfd/symfony-flex/src/PublicAPI/Import/Controller/ImportTaskController.php` |
| GET | `import/v1/tasks/{taskId}/download` | ImportTaskController | `mfd/symfony-flex/src/PublicAPI/Import/Controller/ImportTaskController.php` |
| GET | `integration/v1events` | IntegrationEventController | `mfd/symfony-flex/src/PublicAPI/Integration/Controller/IntegrationEventController.php` |
| POST | `integration/v1events` | IntegrationEventController | `mfd/symfony-flex/src/PublicAPI/Integration/Controller/IntegrationEventController.php` |
| PATCH | `integration/v1events/{id}` | IntegrationEventController | `mfd/symfony-flex/src/PublicAPI/Integration/Controller/IntegrationEventController.php` |
| POST | `integration/v1events/{id}/retry` | IntegrationEventController | `mfd/symfony-flex/src/PublicAPI/Integration/Controller/IntegrationEventController.php` |
| GET | `integration/v1connected-applications` | ApiClientController | `mfd/symfony-flex/src/PublicAPI/Integration/Controller/ApiClientController.php` |
| GET | `item/v1custom-items` | CustomItemController | `mfd/symfony-flex/src/PublicAPI/Item/Controller/CustomItemController.php` |
| POST | `item/v1items` | ItemController | `mfd/symfony-flex/src/PublicAPI/Item/Controller/ItemController.php` |
| GET | `market-segmentation/v1/groups` | GroupController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/GroupController.php` |
| GET | `market-segmentation/v1/groups/{id}` | GroupController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/GroupController.php` |
| POST | `market-segmentation/v1/groups` | GroupController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/GroupController.php` |
| PATCH | `market-segmentation/v1/groups/{id}` | GroupController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/GroupController.php` |
| POST | `market-segmentation/v1/groups/{id}/enable` | GroupController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/GroupController.php` |
| POST | `market-segmentation/v1/groups/{id}/disable` | GroupController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/GroupController.php` |
| DELETE | `market-segmentation/v1/groups/{id}` | GroupController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/GroupController.php` |
| GET | `market-segmentation/v1/segments/{enabled}` | SegmentController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/SegmentController.php` |
| GET | `market-segmentation/v1/segments/{id}` | SegmentController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/SegmentController.php` |
| GET | `market-segmentation/v1/segments/{id}/reservations/{active}` | SegmentController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/SegmentController.php` |
| POST | `market-segmentation/v1/segments` | SegmentController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/SegmentController.php` |
| PATCH | `market-segmentation/v1/segments/{id}` | SegmentController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/SegmentController.php` |
| POST | `market-segmentation/v1/segments/{id}/enable` | SegmentController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/SegmentController.php` |
| POST | `market-segmentation/v1/segments/{id}/disable` | SegmentController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/SegmentController.php` |
| POST | `market-segmentation/v1/segments/{id}/default` | SegmentController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/SegmentController.php` |
| DELETE | `market-segmentation/v1/segments/{id}` | SegmentController | `mfd/symfony-flex/src/PublicAPI/MarketSegmentation/Controller/SegmentController.php` |
| POST | `payments/v1/scheduled-payments/{id}/execute` | ExecuteScheduledPaymentController | `mfd/symfony-flex/src/PublicAPI/Payments/Controller/ExecuteScheduledPaymentController.php` |
| GET | `property/v1system` | SystemController | `mfd/symfony-flex/src/PublicAPI/Property/Controller/SystemController.php` |
| GET | `rates/v1/rate-plans` | RatePlanController | `mfd/symfony-flex/src/PublicAPI/Rates/Controller/RatePlanController.php` |
| GET | `rates/v1/rate-plans/{id}` | RatePlanController | `mfd/symfony-flex/src/PublicAPI/Rates/Controller/RatePlanController.php` |
| POST | `rates/v1/rate-plans` | RatePlanController | `mfd/symfony-flex/src/PublicAPI/Rates/Controller/RatePlanController.php` |
| PATCH | `rates/v1/rate-plans/{id}` | RatePlanController | `mfd/symfony-flex/src/PublicAPI/Rates/Controller/RatePlanController.php` |
| DELETE | `rates/v1/rate-plans/{id}` | RatePlanController | `mfd/symfony-flex/src/PublicAPI/Rates/Controller/RatePlanController.php` |
| GET | `reservation/v1/reservations/{reservationId}/commission` | ReservationCommissionController | `mfd/symfony-flex/src/PublicAPI/Reservation/Controller/ReservationCommissionController.php` |
| PATCH | `reservation/v1/reservations/{reservationId}/rooms/{reservationRoomId}` | ReservationRoomController | `mfd/symfony-flex/src/PublicAPI/Reservation/Controller/ReservationRoomController.php` |
| GET | `rooms/v1/labels` | RoomLabelCatalogController | `mfd/symfony-flex/src/PublicAPI/Rooms/Controller/RoomLabelCatalogController.php` |
| POST | `rooms/v1/out-of-service` | OutOfServiceController | `mfd/symfony-flex/src/PublicAPI/Rooms/Controller/OutOfServiceController.php` |
| PUT | `rooms/v1/{roomTypeId}/areas` | RoomTypeAreasController | `mfd/symfony-flex/src/PublicAPI/Rooms/Controller/RoomTypeAreasController.php` |
| GET | `rooms/v1/{roomTypeId}/areas` | RoomTypeAreasController | `mfd/symfony-flex/src/PublicAPI/Rooms/Controller/RoomTypeAreasController.php` |
| GET | `rooms/v1/units` | UnitController | `mfd/symfony-flex/src/PublicAPI/Rooms/Controller/UnitController.php` |
| GET | `rooms/v1/units/{unitId}` | UnitController | `mfd/symfony-flex/src/PublicAPI/Rooms/Controller/UnitController.php` |
| PATCH | `rooms/v1/units/{unitId}` | UnitController | `mfd/symfony-flex/src/PublicAPI/Rooms/Controller/UnitController.php` |
| GET | `smart-policies/v1/exceptions` | PolicyExceptionController | `mfd/symfony-flex/src/PublicAPI/SmartPolicies/Controller/PolicyExceptionController.php` |
| POST | `smart-policies/v1/exceptions` | PolicyExceptionController | `mfd/symfony-flex/src/PublicAPI/SmartPolicies/Controller/PolicyExceptionController.php` |
| POST | `smart-policies/v1/exceptions/eligible-rates/search` | PolicyExceptionController | `mfd/symfony-flex/src/PublicAPI/SmartPolicies/Controller/PolicyExceptionController.php` |
| GET | `smart-policies/v1/exceptions/{exceptionId}` | PolicyExceptionController | `mfd/symfony-flex/src/PublicAPI/SmartPolicies/Controller/PolicyExceptionController.php` |
| PUT | `smart-policies/v1/exceptions/{exceptionId}` | PolicyExceptionController | `mfd/symfony-flex/src/PublicAPI/SmartPolicies/Controller/PolicyExceptionController.php` |
| DELETE | `smart-policies/v1/exceptions/{exceptionId}` | PolicyExceptionController | `mfd/symfony-flex/src/PublicAPI/SmartPolicies/Controller/PolicyExceptionController.php` |
| PATCH | `smart-policies/v1/exceptions/{exceptionId}` | PolicyExceptionController | `mfd/symfony-flex/src/PublicAPI/SmartPolicies/Controller/PolicyExceptionController.php` |
| POST | `taxes-and-fees/v1/totals` | TotalsController | `mfd/symfony-flex/src/PublicAPI/TaxesAndFees/Controller/TotalsController.php` |

---

## 1.7 MFD Internal Connect Routes

All controllers are at `mfd/application/controllers/connect/`. Public methods become routes at `connect/{ControllerName}/{methodName}`.

| Route Pattern | Controller File | Public Methods |
|---------------|----------------|----------------|
| `connect/Addons/{method}` | `mfd/application/controllers/connect/Addons.php` | find_available, create, update, delete, set_status, reorder, void |
| `connect/Availability/{method}` | `mfd/application/controllers/connect/Availability.php` | get, set, export_xls_availability, get_logs, summary |
| `connect/Calendar/{method}` | `mfd/application/controllers/connect/Calendar.php` | overlapped, events, unassigned_reservations, unassigned_reservation_stats, room_relations, allotment_blocks, groups, calendar_group_stats, room_notes, house_keeping_conditions, auto_assign_reservations, room_lock, room_unlock |
| `connect/Channels/{method}` | `mfd/application/controllers/connect/Channels.php` | reservation_terms |
| `connect/CloudbedsPaymentsOnboarding/{method}` | `mfd/application/controllers/connect/CloudbedsPaymentsOnboarding.php` | refreshUrl, returnUrl, onboardAlphas, onboardStripe |
| `connect/Common/{method}` | `mfd/application/controllers/connect/Common.php` | cache_update, getPropertySwitcherInfo |
| `connect/ConnectWs/{method}` | `mfd/application/controllers/connect/ConnectWs.php` | ws_prepare, ws_bug_report, fail |
| `connect/CreditCard/{method}` | `mfd/application/controllers/connect/CreditCard.php` | list, add, findByReservation, importToReservation, findByCustomerOrReservation, downloadDataFromMa, invalidateCreditCard, restore |
| `connect/CustomBooking/{method}` | `mfd/application/controllers/connect/CustomBooking.php` | find, update |
| `connect/Dashboard/{method}` | `mfd/application/controllers/connect/Dashboard.php` | index, section, outlook, availability, ota, outlook_ota, get_reservation_booking_rooms, top_ten_locations |
| `connect/Emails/{method}` | `mfd/application/controllers/connect/Emails.php` | get_email_delivery_log, resent_from_log, email_view, email_compose, cancel_scheduled_email, send_composed_email, set_active_preference, add_preference_recipients, get_email_template_info, add_email_template, update_email_template, revert_to_default, delete_template, set_active_template, add_email_schedule, update_email_schedule, get_email_schedule, set_active_schedule, delete_schedule |
| `connect/Fact/{method}` | `mfd/application/controllers/connect/Fact.php` | issueInvoice, getTaxes, issueCreditNote |
| `connect/File/{method}` | `mfd/application/controllers/connect/File.php` | downloadPropertyFile |
| `connect/Folios/{method}` | `mfd/application/controllers/connect/Folios.php` | find, route_transactions, move_transactions, unroute_transactions, move_transactions_by_types, route_transactions_by_types, load_folio_configs, saveFolio, update_reservations_folio_configs, save_config, getConfigs, changeReservationConfig, changeGroupProfileConfig, deleteFolio, delete_config, set_default_configuration, getBetValidator, getFoliosModel, reservation_summary |
| `connect/Geocoder/{method}` | `mfd/application/controllers/connect/Geocoder.php` | getCoordinates |
| `connect/GuestReservations/{method}` | `mfd/application/controllers/connect/GuestReservations.php` | *(no public methods)* |
| `connect/Guests/{method}` | `mfd/application/controllers/connect/Guests.php` | find, findDuplicates, filters, export, liveSearch, findOneBaseInfo, findOne, findReservations, findDocuments, uploadDocuments, deleteDocument, updateOne, setStatus, disablePromoContent, updatePhoto, anonymize, exportOne, findMergeData, merge, findNotes, addNote, updateNote, archiveNote, restoreNote |
| `connect/Integrations/{method}` | `mfd/application/controllers/connect/Integrations.php` | generate_eet_receipt, trustYou, disconnect, get_receipts, save_pilot_opt_in, get_clients, get_available_clients, get_client_details, get_dev_account_apps, update_app, send_integration_request, save_police_report_spain, save_czech_sales_params, validate_police_report_spain, save_fact_connection_params, get_payment_gateway, getPropertyInvoiceIntegration, savePropertyInvoiceIntegration, generateInvoice, voidInvoice, get_integration_pii_data, getApiAccessRequestStatus, sendApiCredentialsRequest, sendIntegrationAccessRequest, checkIntegrationRequestStatus, open_receipt, regenerate_client_secret, set_app_settings, refresh_app_settings, activity_log, doorLockSpecificDetails, applicationSettings |
| `connect/Inventory_cache/{method}` | `mfd/application/controllers/connect/Inventory_cache.php` | get, export_xls_cache |
| `connect/Invoices/{method}` | `mfd/application/controllers/connect/Invoices.php` | open_invoice, invoicing_reservation, invoicing_group_profile, findInvoiceSetup, updateInvoiceSetup, changeStatusOne, emailInvoice, findInvoicesAndRecipients, findNonInvoicedTransactions, createReservationInvoice, downloadReservationInvoicePreview, downloadDummyReservationInvoicePreview, requestInvoiceCancel, getInvoiceDataForCreditNote, downloadReservationCreditNotePreview, createReservationCreditNote, downloadReservationCreditNote |
| `connect/ItalyPoliceReport/{method}` | `mfd/application/controllers/connect/ItalyPoliceReport.php` | index, preview, email |
| `connect/ManualRoomRevenue/{method}` | `mfd/application/controllers/connect/ManualRoomRevenue.php` | add |
| `connect/ManualTaxFee/{method}` | `mfd/application/controllers/connect/ManualTaxFee.php` | add, calculateTotal |
| `connect/NightAudit/{method}` | `mfd/application/controllers/connect/NightAudit.php` | status, start |
| `connect/Notes/{method}` | `mfd/application/controllers/connect/Notes.php` | *(no public methods besides constructor)* |
| `connect/Notifications/{method}` | `mfd/application/controllers/connect/Notifications.php` | unsubscribe |
| `connect/Opt_in/{method}` | `mfd/application/controllers/connect/Opt_in.php` | get, save |
| `connect/Packages/{method}` | `mfd/application/controllers/connect/Packages.php` | save, delete, set_active, reset_addons_settings, debug |
| `connect/PayByLink/{method}` | `mfd/application/controllers/connect/PayByLink.php` | create, getUrl, findByType, cancel, resend |
| `connect/Payment/{method}` | `mfd/application/controllers/connect/Payment.php` | add, read, send_payment_request, get_scheduled_payments, getPendingPayments, getSmartPolicyCancellationPayments, getSmartPolicyMaxAuthorizationRange, calculate_payment_fees |
| `connect/PaymentGateways/{method}` | `mfd/application/controllers/connect/PaymentGateways.php` | create, getSettings, generateOnboardingLink, updateStatementDescriptor |
| `connect/PaymentReports/{method}` | `mfd/application/controllers/connect/PaymentReports.php` | gross_revenue, ms_interchange, payment_activity |
| `connect/PayoutReport/{method}` | `mfd/application/controllers/connect/PayoutReport.php` | pastPayouts, pastPayoutsV2, pastPayoutDetails |
| `connect/Price_differentials/{method}` | `mfd/application/controllers/connect/Price_differentials.php` | save, get |
| `connect/Private_file/{method}` | `mfd/application/controllers/connect/Private_file.php` | download |
| `connect/Rates/{method}` | `mfd/application/controllers/connect/Rates.php` | update |
| `connect/Receipt/{method}` | `mfd/application/controllers/connect/Receipt.php` | allocate_transactions, find_receipts, search_allocated_transactions, search_transactions, void |
| `connect/Reports/{method}` | `mfd/application/controllers/connect/Reports.php` | xls, pdf, csv, email, report_transactions, feesList, report_adjustments, house_account_transactions, group_profile_transactions, transactions_by_reservation, report_paymentLedger, payment_reconciliation_report, user_reconciliation_report, daily_revenue_report, tax_report, room_move_report, get_rooms_report, get_channel_production_report, get_account_balances_report, get_room_assignments_report, get_notes_report, save_notes_report_config, notes_check, notes_export, get_daily_report, stock_report, transactions_for_refund_modal, get_police_report, save_police_report_config, police_report_update_conditions, police_check, police_export, get_scheduled_payments_report, invoices_report, future_payouts_report |
| `connect/Reservations/{method}` | `mfd/application/controllers/connect/Reservations.php` | send_email_reservation_folio, getFoliosData, get_print_reservation_folio, reservation_pdf, reservation_xls, group_profile_pdf, group_profile_xls, group_profile_xml, get_reservations_invoices |
| `connect/Roomtypes/{method}` | `mfd/application/controllers/connect/Roomtypes.php` | index, blocks, create, update, delete, find_one, find, reorder, getDefaultRoomFeatures |
| `connect/Security/{method}` | `mfd/application/controllers/connect/Security.php` | renew_recovery_code, verify_ccp_token, cancelNewVerifyAfterEmergencyCode, retry_verification_attempt, add_users_auto_logout, change_property_ownership |
| `connect/Shared_inventory/{method}` | `mfd/application/controllers/connect/Shared_inventory.php` | save, remove |
| `connect/StripeOnboarding/{method}` | `mfd/application/controllers/connect/StripeOnboarding.php` | createExternalAccount |
| `connect/Taxes_and_fees/{method}` | `mfd/application/controllers/connect/Taxes_and_fees.php` | get, save, deactivate, activate |
| `connect/Terminal/{method}` | `mfd/application/controllers/connect/Terminal.php` | terminalList, registerTerminal, deleteTerminal |
| `connect/Tfa/{method}` | `mfd/application/controllers/connect/Tfa.php` | password_confirm |
| `connect/Tos_agreement/{method}` | `mfd/application/controllers/connect/Tos_agreement.php` | accept, is_accepted, check_amplify_tos_criteria |

---

## 1.8 MFD Other Routes

All routes below come from `mfd/application/config/routes.php` (and related route files) and are neither Symfony API routes nor connect-controller routes.

### Authentication & IDP Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `default_controller` | `application/controllers/identity/Login.php` | index |
| `login` | `application/controllers/identity/Login.php` | index |
| `auth` | `application/controllers/identity/Login.php` | index |
| `auth/login` | `application/controllers/identity/Login.php` | index |
| `auth/signin/landing` | `application/controllers/identity/GlobalSignin.php` | index |
| `auth/admin_login` | `application/controllers/identity/AdminLogin.php` | index |
| `auth/logout` | `application/controllers/identity/Logout.php` | index |
| `auth/session_access_token` | `application/controllers/identity/SessionAccessToken.php` | index |
| `auth/session_access_token/refresh` | `application/controllers/identity/SessionAccessToken.php` | refresh |
| `auth/verify_mfa` | `application/controllers/identity/Login.php` | verifyMfa |

### Amplify Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `amplify/getWebsiteEditorLink` | `application/controllers/amplify/DudaIntegration.php` | getWebsiteEditorLink |
| `amplify/getCloudbedsUniversityLink` | `application/controllers/amplify/CloudbedsUniversityIntegration.php` | index |
| `amplify/getRevenueReservationsChartData` | `application/controllers/amplify/AmplifyReports.php` | getRevenueReservationsChartData |
| `amplify/getRevenueReservationsMetaData` | `application/controllers/amplify/AmplifyReports.php` | getRevenueReservationsMetaData |
| `amplify/api/getReservationsCommissionableAmount` | `application/controllers/amplify/api/AmplifyBilling.php` | getReservationsCommissionableAmount |
| `amplify/api/linkReservationsToInvoice` | `application/controllers/amplify/api/AmplifyBilling.php` | linkReservationsToInvoice |
| `amplify/api/getUninvoicedReservations` | `application/controllers/amplify/api/AmplifyBilling.php` | getUninvoicedReservations |
| `amplify/api/getMyAllocatorReservations` | `application/controllers/amplify/api/AmplifyReputation.php` | getMyAllocatorReservations |
| `amplify/api/AmplifyReports/getRevenueReservationsChartData` | `application/controllers/amplify/api/AmplifyReportsApi.php` | getRevenueReservationsChartData |
| `amplify/api/AmplifyReports/getRevenueReservationsMetaData` | `application/controllers/amplify/api/AmplifyReportsApi.php` | getRevenueReservationsMetaData |

### Identity Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `identity/changePassword` | `application/controllers/identity/ResetAuth.php` | changePassword |
| `identity/resetMfa` | `application/controllers/identity/ResetAuth.php` | resetMfa |

### Internal Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `internal/CreateUser` | `application/controllers/internal/CreateUser.php` | create |
| `internal/billingPortalSync` | `application/controllers/internal/BillingPortalSync.php` | sync |
| `internal/Payments/paymentTransactionsSummary` | `application/controllers/internal/InternalPayments.php` | paymentTransactionsSummary |

### OAuth2 Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `auth/oauth2/callback` | `application/controllers/identity/OAuth2/AuthCodeCallback.php` | index |
| `auth/auth_to_callback` | `application/controllers/identity/OAuth2/AuthCodeCallback.php` | index |
| `auth/api-keys/activity-log` | `application/controllers/identity/ApiKeyResources.php` | activity_log |
| `auth/api-keys/resources` | `application/controllers/identity/ApiKeyResources.php` | resources |
| `auth/api-keys/emails` | `application/controllers/identity/ApiKeyResources.php` | emails |
| `auth/oauth/api-keys` | `application/controllers/identity/OAuth2/ApiKey.php` | index |
| `auth/oauth/api-keys/application` | `application/controllers/identity/OAuth2/ApiKey.php` | application |
| `auth/oauth/api-keys/callback` | `application/controllers/identity/OAuth2/ApiKey.php` | callback |
| `auth/oauth/authorize` | `application/controllers/identity/OAuth2/Authorize.php` | index |
| `auth/oauth/token` | `application/controllers/identity/OAuth2/Token.php` | index |
| `auth/oauth/introspect` | `application/controllers/identity/OAuth2/Introspect.php` | index |
| `activate` | `application/controllers/identity/OAuth2/ActivateDevice.php` | index |
| `activate/(.+)` | `application/controllers/identity/OAuth2/ActivateDevice.php` | $1 |

### Booking & Sites Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `billing_portal/(:num)` | `application/controllers/sites/billing_portal.php` | $1 |
| `booking/availability` [GET] | `application/controllers/BookingAvailability.php` | availability |
| `booking/availability` [OPTIONS] | `application/controllers/BookingAvailability.php` | availability |
| `sites/dashboard_reservation` | `application/controllers/booking/reservation.php` | index |
| `reservas` | `application/controllers/booking/reservation.php` | index |
| `optin/setup/(:any)` | `application/controllers/optIn/setup.php` | $1 |
| `optin/done/(:any)` | `application/controllers/optIn/done.php` | $1 |
| `reservation/(.+)` | `application/controllers/booking/reservation.php` | $1 |
| `reservas/(.+)` | `application/controllers/booking/reservation.php` | $1 |
| `connect/(:num)` | `application/controllers/sites/connect.php` | $1 |
| `connect_data/(:num)` | `application/controllers/sites/connect_data.php` | $1 |
| `widget/reservation/(.+)` | `application/controllers/booking/reservation.php` | $1 |
| `widget/reservation` | `application/controllers/booking/reservation.php` | index |
| `apps/(.+)` | `application/controllers/sites/apps.php` | $1 |
| `connect/upgrade/(:any)` | `application/controllers/auth/upgrade.php` | $1 |
| `echo` | `application/controllers/EchoController.php` | index |
| `connect/private_file/reportExport/(:num)/(:any)` | `application/controllers/connect/private_file.php` | download/$1/$2 |
| `reservas/finalizando` | `application/controllers/booking/prepare.php` | index |
| `reservas/concluido` | `application/controllers/booking/done.php` | index |
| `reservas/pesquisa` | `application/controllers/booking/rooms.php` | index |
| `reservation/confirmation` | `application/controllers/booking/done.php` | index |
| `booking/prepare` | `application/controllers/booking/prepare.php` | index |
| `booking/rooms` | `application/controllers/booking/rooms.php` | index |
| `booking/done` | `application/controllers/booking/done.php` | index |

### CRM Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `crm/accounts/list` | `application/controllers/crm/accounts.php` | acc_list |
| `crm` | `application/controllers/crm/welcome.php` | index |

### Association / Portal Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `portal` | `application/controllers/associations/portal.php` | index |
| `reports/(.+)` | `application/controllers/associations/manage_associations.php` | reports/$1 |
| `manage` | `application/controllers/associations/manage_associations.php` | index |
| `manage_users` | `application/controllers/associations/manage_associations.php` | users |
| `manage/(.+)` | `application/controllers/associations/manage_associations.php` | $1 |
| `manage_activity_log` | `application/controllers/associations/manage_associations.php` | activity_log |
| `manage_get_activity_log` | `application/controllers/associations/manage_associations.php` | get_association_activity_log |
| `manage_get_association_activity_list` | `application/controllers/associations/manage_associations.php` | get_association_activity_list |
| `manage_get_email_delivery_log` | `application/controllers/associations/manage_associations.php` | get_email_delivery_log |
| `manage_email_delivery_log` | `application/controllers/associations/manage_associations.php` | email_delivery_log |
| `associations/loader` | `application/controllers/associations/loader.php` | index |
| `properties/configuration` | `application/controllers/properties/GetConfiguration.php` | index |

### Hotel Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `hotel/auto_request` | `application/controllers/ping/auto_request.php` | index |
| `hotel/amenities/all` | `application/controllers/amenities.php` | index |
| `hotel/amenities` [POST] | `application/controllers/amenities.php` | create |
| `hotel/amenities/(:any)` [POST] | `application/controllers/amenities.php` | update/$1 |
| `hotel/amenities/(:any)/delete` [POST] | `application/controllers/amenities.php` | delete/$1 |
| `hotel/add_new_fee_or_tax` | `application/controllers/connect/ManualTaxFee.php` | add |
| `hotel/add_room_revenue` | `application/controllers/connect/ManualRoomRevenue.php` | add |
| `hotel/getIsland` [POST] | `application/controllers/GetIsland.php` | index |

### Payment Page Routes (PayByLink, PaymentElement, etc.)

| Route | Controller File | Method |
|-------|----------------|--------|
| `payment/request/(approved\|declined\|locked\|no_action)/(:any)/(:any)` | `application/controllers/payment/payment_request.php` | confirm/$1/$3 |
| `payment/request/(:any)/(:any)/(approve\|decline)` | `application/controllers/payment/payment_request.php` | action/$2/$3 |
| `payment/request/(:any)/(:any)` | `application/controllers/payment/payment_request.php` | view/$2 |
| `payment/request/(approved\|declined\|locked\|no_action)/(:any)` | `application/controllers/payment/payment_request.php` | confirm/$1/$2 |
| `payment/request/(:any)/(approve\|decline)` | `application/controllers/payment/payment_request.php` | action/$1/$2 |
| `payment/request/(:any)` | `application/controllers/payment/payment_request.php` | view/$1 |
| `payment/PayByLink/(:any)` | `application/controllers/payment/PayByLinkPublic.php` | $1 |
| `payment/PayByLink/v2/(:any)` | `application/controllers/payment/PayByLinkPublicV2.php` | $1 |
| `payment/PayByLink/v3/(:any)` | `application/controllers/payment/PayByLinkPublicV3.php` | $1 |
| `payment/PaymentElement/(:any)` | `application/controllers/payment/PaymentElement.php` | $1 |
| `payment/PaymentElement/v2/error` | `application/controllers/payment/PaymentElementV2Error.php` | report |
| `payment/PaymentElement/v2/(:any)` | `application/controllers/payment/PaymentElementV2.php` | $1 |
| `payments/methods` | `application/controllers/payment/PaymentMethods.php` | index |
| `payments/methods/(:any)/update` | `application/controllers/payment/PaymentMethods.php` | update/$1 |
| `cloudbeds-payments/pricing` | `application/controllers/payment/pricing.php` | view |
| `payment_elements/settings` | `application/controllers/payment_elements/settings.php` | gateway |

### PIE Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `pie/rules/check_pie_connection` | `application/controllers/pie/triggers.php` | check_pie_connection |
| `pie/v2.0/compsets/default-accommodation` | `application/controllers/pie_v2_0/PieV2Compsets.php` | default_accommodation |
| `pie/v2.0/rateManager/getOverallOccupancyData` | `application/controllers/pie_v2_0/RateManager.php` | getOverallOccupancyData |
| `pie/v2.0/overview/getCurrentOccupancy` | `application/controllers/pie_v2_0/Overview.php` | getCurrentOccupancy |
| `pie/v2.0/overview/booking-window-data` | `application/controllers/pie_v2_0/Overview.php` | booking_window_data |
| `pie/v2.0/overview/top-sources` | `application/controllers/pie_v2_0/Overview.php` | top_sources_block_data |
| `pie/v2.0/overview/today-activity` | `application/controllers/pie_v2_0/Overview.php` | today_activity_block_data |
| `pie/v2.0/rates/hotel-rates-with-availability` | `application/controllers/pie_v2_0/PieV2Rates.php` | hotel_rates_with_availability |
| `pie/v2.0/rules/list` | `application/controllers/pie_v2_0/PieV2Rules.php` | get_list |

### MAPI Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `mapi/user/curent` | `application/controllers/mapi/MapiUser.php` | getCurent |
| `mapi/property/(:num)` | `application/controllers/mapi/MapiProperty.php` | getProperty/$1 |
| `mapi/dashboard/status` | `application/controllers/mapi/MapiDashboard.php` | getStatus |
| `mapi/dashboard/reservations` | `application/controllers/mapi/MapiDashboard.php` | listReservations |
| `mapi/dashboard/reservations/(:any)` | `application/controllers/mapi/MapiDashboard.php` | listReservations/$1 |
| `mapi/dashboard/occupancy` | `application/controllers/mapi/MapiDashboard.php` | getOccupancy |
| `mapi/dashboard/overbookings` | `application/controllers/mapi/MapiDashboard.php` | getOverbookings |
| `mapi/dashboard/forecast/summary` | `application/controllers/mapi/MapiDashboardForecast.php` | getSummary |
| `mapi/dashboard/forecast/matrix` | `application/controllers/mapi/MapiDashboardForecast.php` | getMatrix |
| `mapi/dashboard/forecast/graph` | `application/controllers/mapi/MapiDashboardForecast.php` | getGraph |
| `mapi/distribution/closeouts` [GET] | `application/controllers/mapi/MapiDistributionCloseouts.php` | getCloseouts |
| `mapi/distribution/closeouts` [POST] | `application/controllers/mapi/MapiDistributionCloseouts.php` | createCloseouts |
| `mapi/distribution/closeouts` [PUT] | `application/controllers/mapi/MapiDistributionCloseouts.php` | updateCloseout |
| `mapi/distribution/channels` | `application/controllers/mapi/MapiDistributionChannels.php` | getChannels |
| `mapi/reservation/list` | `application/controllers/mapi/MapiReservation.php` | list |

### Cron Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `cron/remove_credit_card_token_two_weeks` | `application/controllers/crons/CreditCardCron.php` | remove_credit_card_token_two_weeks |
| `crons/CreditCard/(.+)` | `application/controllers/crons/CreditCardCron.php` | $1 |
| `crons/myallocator/(.+)` | `application/controllers/crons/MyallocatorCron.php` | $1 |
| `crons/pie/(.+)` | `application/controllers/crons/PieCron.php` | $1 |
| `crons/Reports/(.+)` | `application/controllers/crons/ReportsCron.php` | $1 |
| `crons/reservations/(.+)` | `application/controllers/crons/ReservationsCron.php` | $1 |
| `crons/emails/(.+)` | `application/controllers/crons/EmailsCron.php` | $1 |
| `crons/housekeeping/(.+)` | `application/controllers/crons/HousekeepingCron.php` | $1 |
| `crons/calendarCron/(.+)` | `application/controllers/crons/CalendarCron.php` | $1 |

### Behat Test Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `behat/api/(.+)` | `application/controllers/behat/BehatApi.php` | $1 |
| `behat/cron/(.+)` | `application/controllers/behat/BehatCron.php` | $1 |
| `behat/hotel/(.+)` | `application/controllers/behat/BehatHotel.php` | $1 |
| `behat/payment/(.+)` | `application/controllers/behat/BehatPayment.php` | $1 |
| `behat/myallocator/(.+)` | `application/controllers/behat/BehatMyAllocator.php` | $1 |
| `behat/ma_sync/(.+)` | `application/controllers/behat/BehatMaSyncEvents.php` | $1 |
| `behat/pie/(.+)` | `application/controllers/behat/BehatPie.php` | $1 |
| `behat/roles/(.+)` | `application/controllers/behat/BehatRoles.php` | $1 |
| `behat/transactions/(.+)` | `application/controllers/behat/BehatTransactions.php` | $1 |
| `behat/events/(.+)` | `application/controllers/behat/BehatEvents.php` | $1 |
| `behat/users/(.+)` | `application/controllers/behat/BehatUsers.php` | $1 |
| `behat/stripe/(.+)` | `application/controllers/behat/BehatStripe.php` | $1 |

### Night Audit

| Route | Controller File | Method |
|-------|----------------|--------|
| `night_audit/start` | `application/controllers/connect/NightAudit.php` | start |
| `night_audit/status` | `application/controllers/connect/NightAudit.php` | status |

### Housekeeping

| Route | Controller File | Method |
|-------|----------------|--------|
| `housekeeping/getShowCalendarHousekeepingSetting` | `application/controllers/Housekeeping.php` | getHousekeepingSettings |
| `housekeeping/updateCalendarHousekeepingSetting` | `application/controllers/Housekeeping.php` | updateHousekeepingSettings |

### Booking Engine

| Route | Controller File | Method |
|-------|----------------|--------|
| `booking_engine/whitelisteddomains/delete` | `application/controllers/booking_engine/WhitelistedDomains.php` | delete |
| `booking_engine/whitelisteddomains/add` | `application/controllers/booking_engine/WhitelistedDomains.php` | add |
| `booking_engine/whitelisteddomains/list` | `application/controllers/booking_engine/WhitelistedDomains.php` | list |
| `booking_engine/immersiveexperience/create` | `application/controllers/booking_engine/ImmersiveExperience.php` | create |

### Legacy API v1 Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `api/hotels/near` | `application/controllers/api/ApiV1Hotels.php` | near |
| `api/hotels` | `application/controllers/api/ApiV1Hotels.php` | index |
| `api/hotels/details` | `application/controllers/api/ApiV1Hotels.php` | details |
| `api/hotels/(.+)` | `application/controllers/api/ApiV1Hotels.php` | $1 |
| `api/rooms/hotel` | `application/controllers/api/ApiV1Rooms.php` | hotel |
| `api/rooms` | `application/controllers/api/ApiV1Rooms.php` | index |
| `api/rooms/(:any)` | `application/controllers/api/ApiV1Rooms.php` | $1 |
| `api/rates` | `application/controllers/api/ApiV1Rates.php` | index |
| `api/crm/(:any)` | `application/controllers/api/ApiV1Crm.php` | $1 |
| `api/import/(:any)` | `application/controllers/api/ApiV1Import.php` | $1 |
| `api/pie/(:any)` | `application/controllers/api/ApiV1Pie.php` | $1 |
| `api/tests/(:any)` | `application/controllers/api/ApiV1Tests.php` | $1 |
| `api/accounting/(:any)` | `application/controllers/api/ApiV1Accounting.php` | $1 |
| `app_button/(:any)` | `application/controllers/app_button.php` | index/$1 |
| `api/getDashboard` | `application/controllers/api/ApiV1Dashboard.php` | index |
| `api/getReservationArrivals` | `application/controllers/api/ApiV1Reservation.php` | arrivals |
| `api/getReservationInHouse` | `application/controllers/api/ApiV1Reservation.php` | in_house |
| `api/getReservation` | `application/controllers/api/ApiV1Reservation.php` | index |
| `api/getReservationDepartures` | `application/controllers/api/ApiV1Reservation.php` | departures |
| `api/getReservationAssignments` | `application/controllers/api/ApiV1Reservation.php` | assignments |
| `api/postReservationCheckIn` | `application/controllers/api/ApiV1Reservation.php` | checkin |
| `api/postReservationCheckOut` | `application/controllers/api/ApiV1Reservation.php` | checkout |
| `api/getReservationInvoiceInformation` | `application/controllers/api/ApiV1Reservation.php` | invoice |
| `api/getRoomsUnassigned` | `application/controllers/api/ApiV1Room.php` | unassigned |
| `api/postRoomAssign` | `application/controllers/api/ApiV1Room.php` | assign |
| `api/postRoomCheckIn` | `application/controllers/api/ApiV1Room.php` | checkin |
| `api/postRoomCheckOut` | `application/controllers/api/ApiV1Room.php` | checkout |
| `api/getGuest` | `application/controllers/api/ApiV1Guest.php` | index |
| `api/getGuestsByStatus` | `application/controllers/api/ApiV1Guest.php` | status |
| `api/getGuestList` | `application/controllers/api/ApiV1Guest.php` | list |
| `api/getGuestsModified` | `application/controllers/api/ApiV1Guest.php` | modified |
| `api/postGuestCreditCard` | `application/controllers/api/ApiV1Guest.php` | add_card |
| `api/getPaymentRecent` | `application/controllers/api/ApiV1Payment.php` | recent |
| `api/getPaymentList` | `application/controllers/api/ApiV1Payment.php` | list |
| `api/getRoomTypes` | `application/controllers/api/ApiV1Rooms.php` | room_types |
| `api/getHotelRoomTypes` | `application/controllers/api/ApiV1Rooms.php` | hotel_room_types |
| `api/getAvailableRoomTypes` | `application/controllers/api/ApiV1Rooms.php` | available_room_types |
| `api/postReservation` | `application/controllers/api/ApiV1ReservationController.php` | add |
| `api/getRate` | `application/controllers/api/ApiV1Rates.php` | get_rate |
| `api/getHotels` | `application/controllers/api/ApiV1Hotels.php` | list |
| `api/getHotelDetails` | `application/controllers/api/ApiV1Hotels.php` | hotel_details |
| `api/getDebug` | `application/controllers/api/ApiV1Debug.php` | get |
| `api/postDebug` | `application/controllers/api/ApiV1Debug.php` | post |
| `api/getPropertiesTrustYou` | `application/controllers/api/ApiV1Hotels.php` | trustyou |
| `api/postTrustYouAccount` | `application/controllers/api/ApiV1Hotels.php` | trustyou_acc |
| `api/EZOnboarding` | `application/controllers/EZOnboarding.php` | index |
| `api/EZOnboarding/(:any)` | `application/controllers/EZOnboarding.php` | $1 |

### Guest Profiles Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `guest-profiles/v1/profiles` | `application/controllers/guest_profiles/ProfileController.php` | index |
| `guest-profiles/v1/profiles/(:num)` | `application/controllers/guest_profiles/ProfileController.php` | profile/$1 |
| `guest-profiles/v1/profiles/(:num)/stats` | `application/controllers/guest_profiles/ProfileController.php` | stats/$1 |
| `guest-profiles/v1/profiles/(:num)/sources` | `application/controllers/guest_profiles/ProfileController.php` | sources/$1 |
| `guest-profiles/v1/profiles/filters` | `application/controllers/guest_profiles/Profile/FilterController.php` | index |
| `guest-profiles/v1/profiles/filters/statuses` | `application/controllers/guest_profiles/Profile/FilterController.php` | statuses |
| `guest-profiles/v1/profiles/(:num)/notes` | `application/controllers/guest_profiles/Profile/NoteController.php` | index/$1 |
| `guest-profiles/v1/profiles/(:num)/notes/(:num)` | `application/controllers/guest_profiles/Profile/NoteController.php` | note/$1/$2 |
| `guest-profiles/v1/profiles/(:num)/notes/(:num)/archive` | `application/controllers/guest_profiles/Profile/NoteController.php` | archive/$1/$2 |
| `guest-profiles/v1/profiles/(:num)/notes/(:num)/restore` | `application/controllers/guest_profiles/Profile/NoteController.php` | restore/$1/$2 |
| `guest-profiles/v1/profiles/(:num)/custom-fields` | `application/controllers/guest_profiles/Profile/CustomFieldController.php` | index/$1 |
| `guest-profiles/v1/profiles/(:num)/documents` | `application/controllers/guest_profiles/Profile/DocumentController.php` | index/$1 |
| `guest-profiles/v1/profiles/(:num)/documents/(:num)` | `application/controllers/guest_profiles/Profile/DocumentController.php` | document/$1/$2 |
| `guest-profiles/v1/profiles/(:num)/reservations` | `application/controllers/guest_profiles/Profile/ReservationController.php` | index/$1 |
| `guest-profiles/v1/profiles/(:num)/pii-field` | `application/controllers/guest_profiles/ProfileController.php` | profile_pii_field/$1 |
| `guest-profiles/v1/profiles/(:num)/photo` | `application/controllers/guest_profiles/ProfileController.php` | photo/$1 |
| `guest-profiles/v1/profiles/(:num)/anonymize` | `application/controllers/guest_profiles/ProfileController.php` | anonymize/$1 |
| `guest-profiles/v1/profiles/(:num)/merged-profiles` | `application/controllers/guest_profiles/Profile/MergedProfileController.php` | index/$1 |
| `guest-profiles/v1/merges` | `application/controllers/guest_profiles/MergeController.php` | index |
| `guest-profiles/v1/merges/(:num)/unmerge` | `application/controllers/guest_profiles/MergeController.php` | unmerge/$1 |
| `guest-profiles/v1/merges/suggested` | `application/controllers/guest_profiles/MergeController.php` | suggested |

### Reservations & Group Profiles

| Route | Controller File | Method |
|-------|----------------|--------|
| `reservations/reservations/(:any)` | `application/controllers/reservations/ResGpReservations.php` | $1 |
| `reservations/(:any)/(:any)` | `application/controllers/reservations/$1.php` | $2 |
| `reservations/(:any)` | `application/controllers/reservations/ResGpReservations.php` | $1 |
| `group_profiles/notes/(:any)` | `application/controllers/group_profiles/GroupProfilesNotes.php` | $1 |
| `group_profiles/reservations/(:any)` | `application/controllers/group_profiles/GroupProfilesReservations.php` | $1 |
| `group_profiles/email/(:any)` | `application/controllers/group_profiles/GroupProfilesEmail.php` | $1 |
| `group_profiles/(:any)/(:any)` | `application/controllers/group_profiles/$1.php` | $2 |
| `group_profiles/(:any)` | `application/controllers/group_profiles/group_profiles.php` | $1 |
| `allotment_blocks/notes/(:any)` | `application/controllers/allotment_blocks/AlottmentBlocksNotes.php` | $1 |
| `allotment_blocks/reservations/(:any)` | `application/controllers/allotment_blocks/AlottmentBlocksReservations.php` | $1 |
| `allotment_blocks/(:any)/(:any)` | `application/controllers/allotment_blocks/$1.php` | $2 |
| `allotment_blocks/(:any)` | `application/controllers/allotment_blocks/allotment_blocks.php` | $1 |

### Connect Notes Aliases (deprecated)

| Route | Controller File | Method |
|-------|----------------|--------|
| `connect/notes/findGuestNotes` | `application/controllers/connect/guests.php` | findNotes |
| `connect/notes/addGuestNote` | `application/controllers/connect/guests.php` | addNote |
| `connect/notes/updateGuestNote` | `application/controllers/connect/guests.php` | updateNote |
| `connect/notes/archiveGuestNote` | `application/controllers/connect/guests.php` | archiveNote |
| `connect/notes/restoreGuestNote` | `application/controllers/connect/guests.php` | restoreNote |

### MyAllocator / VRBO

| Route | Controller File | Method |
|-------|----------------|--------|
| `booking/myallocator_v2` | `application/controllers/MyallocatorV2.php` | ingest |
| `myallocator/proxy/(.+)` | `application/controllers/MyallocatorProxy.php` | proxy/$1 |
| `vrboBus/advertisers` | `application/controllers/myallocator_channel/vrboBookingUpdate.php` | advertisers |
| `vrboBus/bookings` | `application/controllers/myallocator_channel/vrboBookingUpdate.php` | bookingUpdates |
| `vrboBus/booking` | `application/controllers/myallocator_channel/vrboBookingUpdate.php` | bookingUpdate |

### Smart Policies

| Route | Controller File | Method |
|-------|----------------|--------|
| `smartpolicies/packages/(:any)` | `application/controllers/smartpolicies/SmartPoliciesPackages.php` | $1 |

### OpenAPI Documentation

| Route | Controller File | Method |
|-------|----------------|--------|
| `system/doc` | `application/controllers/system/OpenApi.php` | index |
| `system/doc/json` | `application/controllers/system/OpenApi.php` | json |
| `system/doc/yaml` | `application/controllers/system/OpenApi.php` | yaml |
| `system/doc/payments` | `application/controllers/system/OpenApi.php` | payments |

### Landing Page Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `landing_page` | `application/controllers/home/landing_page.php` | index |
| `landing_page/(.+)` | `application/controllers/home/landing_page.php` | $1 |
| `sitemap.xml` | `application/controllers/sitemap.php` | index |
| `robots.txt` | `application/controllers/sitemap.php` | robots |
| `landing/(.+)/(.+)` | `application/controllers/landing_page.php` | handle/$2 |
| `landing/(.+)` | `application/controllers/landing_page.php` | handle/$1 |

### Error Pages

| Route | Controller File | Method |
|-------|----------------|--------|
| `error/(.+)` | `application/controllers/error_controller.php` | $1 |
| `404_override` | `application/controllers/error_controller.php` | e404 |

### Common / Misc Routes

| Route | Controller File | Method |
|-------|----------------|--------|
| `countries/(:any)/subdivisions` | `application/controllers/countries.php` | subdivisions/$1 |
| `sdk/invoices/(.+)` | `application/controllers/sdk/SdkInvoices.php` | $1 |
| `opt_in/(.+)` | `application/controllers/OptIn.php` | $1 |
| `optin/(.+)` | `application/controllers/OptIn.php` | $1 |
| `my_organization/roles/(.+)` | `application/controllers/my_organization/MyOrgRoles.php` | $1 |
| `my_organization/users/(.+)` | `application/controllers/my_organization/MyOrgUsers.php` | $1 |
| `connect/ws/(.+)` | `application/controllers/connect/ConnectWs.php` | $1 |

### Fix/Test Controllers

| Route | Controller File | Method |
|-------|----------------|--------|
| `fix/allotment_blocks/(.+)` | `application/controllers/fix/AllotmentBlocksFix.php` | $1 |
| `fix/guests/(.+)` | `application/controllers/fix/GuestsFix.php` | $1 |
| `fix/import/(.+)` | `application/controllers/fix/ImportFix.php` | $1 |
| `fix/inventory_cache/(.+)` | `application/controllers/fix/InventoryCacheFix.php` | $1 |
| `fix/payments/(.+)` | `application/controllers/fix/PaymentsFix.php` | $1 |
| `fix/persons/(.+)` | `application/controllers/fix/PersonsFix.php` | $1 |
| `fix/pie/(.+)` | `application/controllers/fix/PieFix.php` | $1 |
| `test/Payment_gateways/(.+)` | `application/controllers/test/Payment_gatewaysTest.php` | $1 |
| `test/Socket/(.+)` | `application/controllers/test/SocketTest.php` | $1 |

### Deploy Scripts

| Route | Controller File | Method |
|-------|----------------|--------|
| `scripts/compile-di-container` | `application/controllers/scripts/compileDiContainer.php` | index |
## 1.8.1 OpenAPI Payments Spec (MFD internal documentation)

Source: `mfd/application/controllers/system/OpenApi.php` → `generatePaymentsDoc()` method.
This spec is served at `/system/OpenApi/payments` (staging only) and documents the MFD connect/payment routes with full OpenAPI annotations.

The following routes are documented in the OpenAPI payments spec:

| Route | Controller File | HTTP Method |
|-------|----------------|-------------|
| `/connect/payment/add` | `mfd/application/controllers/connect/Payment.php` | POST |
| `/connect/payment/read` | `mfd/application/controllers/connect/Payment.php` | POST |
| `/connect/payment/send_payment_request` | `mfd/application/controllers/connect/Payment.php` | POST |
| `/connect/payment/get_scheduled_payments` | `mfd/application/controllers/connect/Payment.php` | POST |
| `/connect/payment/getPendingPayments` | `mfd/application/controllers/connect/Payment.php` | POST |
| `/connect/payment/getSmartPolicyCancellationPayments` | `mfd/application/controllers/connect/Payment.php` | POST |
| `/connect/payment/getSmartPolicyMaxAuthorizationRange` | `mfd/application/controllers/connect/Payment.php` | POST |
| `/connect/PayoutReport/pastPayouts` | `mfd/application/controllers/connect/PayoutReport.php` | POST |
| `/connect/PayoutReport/pastPayoutsV2` | `mfd/application/controllers/connect/PayoutReport.php` | POST |
| `/connect/PayoutReport/pastPayoutDetails` | `mfd/application/controllers/connect/PayoutReport.php` | POST |
| `/connect/terminal/TerminalList` | `mfd/application/controllers/connect/Terminal.php` | POST |
| `/connect/terminal/registerTerminal` | `mfd/application/controllers/connect/Terminal.php` | POST |
| `/connect/terminal/deleteTerminal` | `mfd/application/controllers/connect/Terminal.php` | POST |
| `/connect/CreditCard/add` | `mfd/application/controllers/connect/CreditCard.php` | POST |
| `/connect/CreditCard/findByReservation` | `mfd/application/controllers/connect/CreditCard.php` | POST |
| `/connect/CreditCard/importToReservation` | `mfd/application/controllers/connect/CreditCard.php` | POST |
| `/connect/CreditCard/findByCustomerOrReservation` | `mfd/application/controllers/connect/CreditCard.php` | POST |
| `/connect/PaymentGateways/getSettings` | `mfd/application/controllers/connect/PaymentGateways.php` | POST |
| `/connect/PaymentGateways/updateStatementDescriptor` | `mfd/application/controllers/connect/PaymentGateways.php` | POST |
| `/connect/tos_agreement/accept` | `mfd/application/controllers/connect/Tos_agreement.php` | POST |
| `/connect/tos_agreement/is_accepted` | `mfd/application/controllers/connect/Tos_agreement.php` | POST |
| `/connect/tos_agreement/check_amplify_tos_criteria` | `mfd/application/controllers/connect/Tos_agreement.php` | POST |
| `/connect/PayByLink/create` | `mfd/application/controllers/connect/PayByLink.php` | POST |
| `/connect/PayByLink/getUrl` | `mfd/application/controllers/connect/PayByLink.php` | POST |
| `/connect/PayByLink/findByType` | `mfd/application/controllers/connect/PayByLink.php` | POST |
| `/connect/PayByLink/cancel` | `mfd/application/controllers/connect/PayByLink.php` | POST |
| `/connect/PayByLink/resend` | `mfd/application/controllers/connect/PayByLink.php` | POST |
| `/report/monthly_statement/details` | `mfd/application/controllers/report/Monthly_statement.php` | POST |
| `/report/monthly_statement/summary` | `mfd/application/controllers/report/Monthly_statement.php` | POST |
| `/report/monthly_statement/generateMissingMonthlyStatements` | `mfd/application/controllers/report/Monthly_statement.php` | POST |
| `/connect/reports/feesList` | `mfd/application/controllers/connect/Reports.php` | POST |
| `/connect/reports/transactions_by_reservation` | `mfd/application/controllers/connect/Reports.php` | POST |
| `/connect/reports/future_payouts_report` | `mfd/application/controllers/connect/Reports.php` | POST |
| `/payment/PaymentElement/settings` | `mfd/application/controllers/payment/PaymentElement.php` | POST |
| `/payment/PayByLink/v3/pay` | `mfd/application/controllers/payment/PayByLinkPublicV3.php` | POST |
| `/payment/PayByLink/v3/frontError` | `mfd/application/controllers/payment/PayByLinkPublicV3.php` | POST |
| `/payment/Adyen/terminalCardAcquisition` | `mfd/application/controllers/payment/Adyen.php` | POST |
| `/payment/Adyen/terminalPayment` | `mfd/application/controllers/payment/Adyen.php` | POST |
| `/payment/PaymentElement/v2/error` | `mfd/application/controllers/payment/PaymentElementV2Error.php` | POST |
| `/payments/methods` | `mfd/application/controllers/payment/PaymentMethods.php` | GET |
| `/payments/methods/{id}/update` | `mfd/application/controllers/payment/PaymentMethods.php` | POST |
| `/payment/PayByLink/v2/pay` | `mfd/application/controllers/payment/PayByLinkPublicV2.php` | POST |
| `/payment/PaymentTransactions/getInProgressList` | `mfd/application/controllers/payment/PaymentTransactions.php` | POST |
| `/payment/PaymentElement/v2/settings` | `mfd/application/controllers/payment/PaymentElementV2.php` | POST |
| `/payment/stripe/getTerminalConnectionToken` | `mfd/application/controllers/payment/Stripe.php` | POST |
| `/payment/PayByLink/loadGuestPage` | `mfd/application/controllers/payment/PayByLinkPublic.php` | GET |
| `/payment/PayByLink/getBillingDetails` | `mfd/application/controllers/payment/PayByLinkPublic.php` | GET |
| `/payment/PayByLink/labels` | `mfd/application/controllers/payment/PayByLinkPublic.php` | GET |
| `/payment/PayByLink/terms` | `mfd/application/controllers/payment/PayByLinkPublic.php` | GET |
| `/payment/PayByLink/pay` | `mfd/application/controllers/payment/PayByLinkPublic.php` | POST |
| `/payment/PayByLink/checkPaymentStatus` | `mfd/application/controllers/payment/PayByLinkPublic.php` | GET |

The spec also includes DTO schemas from:
- `classes/Core/Payment/` — payment DTOs, PayByLink DTOs, payment report DTOs, payment fees DTOs
- `classes/Core/CreditCards/` — credit card DTOs
- `classes/Core/PaymentMethods/` — payment method DTOs
- `classes/Core/PaymentV3/` — pending payment DTOs
- `vendor/cloudbeds/payments-processing-php/src/api/v1.0/Dtos` — payments-processing-php SDK DTOs

---

## 1.9 payments-configuration-service

Spring Boot Java service. Routes extracted from controller annotations.

| HTTP Method | Route Path | Controller | Method |
|------------|-----------|-----------|--------|
| POST | `/v1.0/property/onboard` | OnboardingController | `onboard` |
| GET | `/v1.0/onboarding/processors/{processorName}/banks` | OnboardingController | `getByProcessorName` |
| GET | `/v1.0/onboarding/property/{propertyId}/processors/{processorName}/status` | OnboardingController | `getOnboardingStatus` |
| POST | `/v1.0/onboarding/property/{propertyId}/processors/{processorName}/additional-data` | OnboardingController | `submitAdditionalOnboardingData` |
| GET | `/management/health` | ManagementController | `health` |
| POST | `/v1.0/tokenex/authentication_key` | TokenExController | `generateAuthenticationKey` |
| POST | `/dev/republish_property_processor_events` | DevController | `republishPropertyProcessorEvents` |
| GET | `/dev/update_dlocal_credentials/{propertyId}` | DevController | `updateDLocalCredentials` |
| POST | `/dev/update_kyc_response` | DevController | `updateKycResponse` |
| GET | `/dev/onboard-data/{propertyId}` | DevController | `getOnboardData` |
| PATCH | `/dev/update_onboard_data/{propertyId}` | DevController | `updateOnboardData` |
| PATCH | `/dev/create_bank_account/{propertyId}` | DevController | `createdBankAccount` |
| GET | `/dev/update-dlocal-property-credentials` | DevController | `updateDlocalPropertyCredentials` |
| GET | `/dev/recreate-all-dlocal-wrong-bank-accounts` | DevController | `recreateAllWrongDLocalBankAccount` |
| GET | `/dev/recreate-dlocal-wrong-bank-accounts/{propertyId}` | DevController | `recreateWrongDLocalBankAccountForProperty` |
| GET | `/dev/get-file/{fileId}` | DevController | `getFile` |
| POST | `/dev/consume-dlocal-account-webhook` | DevController | `consumeDLocalAccountWebhook` |
| PATCH | `/dev/trigger-onboarding-notification/{propertyId}` | DevController | `triggerOnboardingNotification` |
| POST | `/dev/trigger-instant-payout-notification/{propertyId}` | DevController | `triggerInstantPayoutNotification` |
| GET | `/dev/trigger-update-property-pmc/{propertyId}` | DevController | `triggerUpdatePropertyPmc` |
| GET | `/dev/update-property-pmc/{propertyId}` | DevController | `updatePropertyPmc` |
| POST | `/dev/update-pmc` | DevController | `updateStripePaymentMethodConfiguration` |
| GET | `/dev/fix-default-auth-release-for-dlocal` | DevController | `fixDefaultAuthReleaseForDLocal` |
| GET | `/v1.0/property` | PropertyController | `read` |
| GET | `/v1.0/property/{propertyId}/payment-methods` | PropertyPaymentMethodsController | `getPaymentMethods` |
| POST | `/v1.0/property/{propertyId}/payment-methods/{paymentMethodId}` | PropertyPaymentMethodsController | `updatePaymentMethod` |
| DELETE | `/v1.0/property/{propertyId}/payment-methods/{paymentMethodId}` | PropertyPaymentMethodsController | `deletePaymentMethod` |
| POST | `/v1.0/property/{propertyId}/payment-methods` | PropertyPaymentMethodsController | `addPaymentMethod` |
| GET | `/v1.0/property-processors` | PropertyProcessorsController | `getProcessors` |
| POST | `/v1.0/property-processors` | PropertyProcessorsController | `create` |
| POST | `/v1.0/property-processors/{propertyId}/processor/{processorName}/state/{enabled}` | PropertyProcessorsController | `updateState` |
| POST | `/behat/connectDLocal` | BehatController | `connectDLocal` |
| POST | `/v1.0/property/{propertyId}/stripe-session` | StripeController | `createStripeSessionToken` |
| GET | `/v1.0/property/{propertyId}/stripe-financing-offers` | StripeController | `getFinancingOffers` |
| GET | `/v1.0/property/{propertyId}/stripe-banner-configuration` | StripeController | `getStripeBalance` |
| GET | `/v1.0/property/{propertyId}/settings` | PropertySettingsController | `getSettings` |
| POST | `/v1.0/property/{propertyId}/settings` | PropertySettingsController | `updatePropertySettings` |
| GET | `/v1.0/property/{propertyId}/credit-card-settings` | PropertySettingsController | `getCreditCardSettings` |
| POST | `/v1.0/property/{propertyId}/credit-card-settings` | PropertySettingsController | `updateCreditCardSettings` |
| POST | `/v1.0/property/{propertyId}/authorization-settings` | PropertySettingsController | `updateAuthorizationSettings` |
| POST | `/v1.0/property/{propertyId}/channel-instructions` | PropertySettingsController | `updateChannelInstructionsSettings` |
| GET | `/v1.0/property/billing_details` | BillingDetailsController | `getBillingDetails` |
| POST | `/v1.0/property/billing_details` | BillingDetailsController | `updateBillingDetails` |

## 1.10 accounting-service

Spring Boot Java service. Routes extracted from OpenAPI spec (`accounting-openapi.yaml`) plus internal controller annotations. All OpenAPI routes are served under a property header (`x-property-id`).

### OpenAPI-defined routes

| HTTP Method | Route Path | Controller | Method |
|------------|-----------|-----------|--------|
| GET | `/accounting/v1.0/settings` | SettingsController | `getSettings` |
| PATCH | `/accounting/v1.0/settings` | SettingsController | `patchSettings` |
| POST | `/accounting/v1.0/deposits/transfer` | DepositController | `postDepositsTransfer` |
| GET | `/accounting/v1.0/deposits/balance` | DepositController | `getDepositBalance` |
| GET | `/accounting/v1.0/deposits/transactions` | DepositController | `getDepositTransactions` |
| GET | `/accounting/v1.0/accounts-receivable-ledgers` | AccountsReceivableLedgerController | `getAccountsReceivableLedgers` |
| POST | `/accounting/v1.0/accounts-receivable-ledgers` | AccountsReceivableLedgerController | `postAccountsReceivableLedger` |
| PATCH | `/accounting/v1.0/accounts-receivable-ledgers` | AccountsReceivableLedgerController | `patchAccountsReceivableLedger` |
| GET | `/accounting/v1.0/accounts-receivable-ledgers/{accountsReceivableLedgerId}` | AccountsReceivableLedgerController | `getAccountsReceivableLedgerById` |
| GET | `/accounting/v1.0/accounts-receivable-ledgers/{accountsReceivableLedgerId}/transactions` | AccountsReceivableLedgerController | `getAccountsReceivableLedgerTransactions` |
| GET | `/accounting/v1.0/accounts-receivable-ledgers/totals` | AccountsReceivableLedgerController | `getAccountsReceivableLedgerTotals` |
| POST | `/accounting/v1.0/accounts-receivable-ledgers/{accountsReceivableLedgerId}/reservation/{reservationId}/balance-transfer` | AccountsReceivableLedgerController | `postAccountsReceivableLedgerReservationBalanceTransfer` |
| DELETE | `/accounting/v1.0/accounts-receivable-ledgers/{accountsReceivableLedgerId}/reservation/{reservationId}/balance-transfer` | AccountsReceivableLedgerController | `deleteAccountsReceivableLedgerReservationBalanceTransfer` |
| POST | `/accounting/v1.0/accounts-receivable-ledgers/{accountsReceivableLedgerId}/group-profile/{groupProfileId}/balance-transfer` | AccountsReceivableLedgerController | `postAccountsReceivableLedgerGroupBalanceTransfer` |
| GET | `/accounting/v1.0/accounts-receivable-ledgers/reservation/{reservationId}/balance-transfer` | AccountsReceivableLedgerController | `getAccountsReceivableLedgerReservationBalanceTransfer` |
| GET | `/accounting/v1.0/custom-general-ledger-codes` | CustomGeneralLedgerCodesController | `getCustomGeneralLedgerCodes` |
| PUT | `/accounting/v1.0/custom-general-ledger-codes` | CustomGeneralLedgerCodesController | `putCustomGeneralLedgerCodes` |
| GET | `/accounting/v1.0/custom-transaction-codes` | CustomTransactionCodesController | `getCustomTransactionCodes` |
| PUT | `/accounting/v1.0/custom-transaction-codes` | CustomTransactionCodesController | `putCustomTransactionCodes` |
| POST | `/accounting/v1.0/custom-transaction-codes/initialize` | CustomTransactionCodesController | `initializeCustomTransactionCodes` |
| POST | `/accounting/v1.0/transactions` | TransactionsController | `listTransactions` |
| POST | `/accounting/v1.0/pending-transactions` | TransactionsController | `listPendingTransactions` |
| GET | `/accounting/v1.0/folios` | FolioTransactionsController | `getFolios` |
| POST | `/accounting/v1.0/folios` | FolioTransactionsController | `createFolio` |
| PUT | `/accounting/v1.0/folios/{id}` | FolioTransactionsController | `updateFolio` |
| DELETE | `/accounting/v1.0/folios/{id}` | FolioTransactionsController | `deleteFolio` |
| POST | `/accounting/v1.0/folios/transactions/move` | FolioTransactionsController | `moveTransactions` |
| POST | `/accounting/v1.0/folios/transactions/route` | FolioTransactionsController | `routeTransactions` |
| POST | `/accounting/v1.0/folios/transactions/unroute` | FolioTransactionsController | `unrouteTransactions` |
| POST | `/accounting/v1.0/folios/transactions` | FolioTransactionsController | `listFolioTransactions` |
| GET | `/accounting/v1.0/folios/summary` | FolioTransactionsController | `getFoliosSummary` |
| GET | `/accounting/v1.0/trial-balance/configuration/status` | TrialBalanceController | `isTrialBalanceConfigured` |
| POST | `/accounting/v1.0/trial-balance/configuration/calculate` | TrialBalanceController | `calculateTrialBalance` |
| GET | `/accounting/v1.0/trial-balance/configuration` | TrialBalanceController | `getTrialBalanceConfiguration` |
| POST | `/accounting/v1.0/trial-balance/configuration` | TrialBalanceController | `setTrialBalance` |
| GET | `/accounting/v1.0/trial-balance/report` | TrialBalanceController | `getTrialBalanceReport` |
| GET | `/accounting/v1.0/internal-transaction-codes` | InternalTransactionCodesController | `getInternalTransactionCodes` |
| GET | `/accounting/v1.0/source-balances/{sourceKind}/{sourceId}` | SourceBalanceController | `getSourceBalanceBySource` |
| GET | `/accounting/v1.0/source-balances/snapshots/{reservationId}` | SourceBalanceController | `getSourceBalanceSnapshotBySource` |
| GET | `/accounting/v1.0/folios/configurations` | FolioConfigurationController | `getFolioConfigurations` |
| PUT | `/accounting/v1.0/folios/configurations` | FolioConfigurationController | `saveFolioConfiguration` |
| PATCH | `/accounting/v1.0/folios/configurations/{id}` | FolioConfigurationController | `patchFolioConfiguration` |
| GET | `/accounting/v1.0/folios/configurations/{id}` | FolioConfigurationController | `getFolioConfiguration` |
| DELETE | `/accounting/v1.0/folios/configurations/{id}` | FolioConfigurationController | `deleteFolioConfiguration` |
| GET | `/accounting/v1.0/folios/configurations/sources` | FolioConfigurationController | `getFolioConfigurationSource` |
| PUT | `/accounting/v1.0/folios/configurations/sources` | FolioConfigurationController | `assignFolioConfigurationToSource` |
| GET | `/accounting/v1.0/folios/rules` | FolioConfigurationController | `getRoutingRules` |
| POST | `/accounting/v1.0/folios/rules` | FolioConfigurationController | `createRoutingRule` |
| PUT | `/accounting/v1.0/folios/rules` | FolioConfigurationController | `updateRoutingRule` |

### Internal/non-OpenAPI routes

| HTTP Method | Route Path | Controller | Method |
|------------|-----------|-----------|--------|
| PUT | `/accounting/v1.0/property/{propertyId}/internal/processing` | InternalProcessingController | `updateInternalProcessingByPropertyId` |
| GET | `/accounting/v1.0/property/{propertyId}/internal` | InternalProcessingController | `getProperty` |
| GET | `/accounting/v1.0/update-transactions-datetime/{propertyId}/{createdAtStart}/{createdAtEnd}/{serviceDate}/{queryLimit}` | InternalProcessingController | `updateTransactionsDatetime` |
| ALL | `/error` | TomcatExceptionController | `handleError` |

## 1.11 payment-element-api-service

Laravel PHP service. Routes from `web.php` and `KeyController.php` `#[Route]` attributes.

| HTTP Method | Route Path | Controller | Method |
|------------|-----------|-----------|--------|
| GET | `/health/liveness` | (inline closure) | health liveness check |
| GET | `/health/readiness` | (inline closure) | health readiness check |
| GET | `/health/check` | HealthCheckJsonResultsController | health check |
| GET | `/health` | HealthCheckJsonResultsController | health check |
| POST | `/v1/keys` | KeyController | `store` (issue API key) |
| GET | `/v1/keys` | KeyController | `index` (list API keys) |
| DELETE | `/v1/keys/{identity}` | KeyController | `destroy` (revoke API key) |

## 1.12 payment-methods-service-php

Laravel PHP service. Routes from `web.php`, `TokenController.php`, and `HashController.php` `#[Route]` attributes.

| HTTP Method | Route Path | Controller | Method |
|------------|-----------|-----------|--------|
| GET | `/health/liveness` | (inline closure) | health liveness check |
| GET | `/health/readiness` | (inline closure) | health readiness check |
| GET | `/check` | HealthCheckJsonResultsController | health check |
| POST | `/v1/payment-methods` | TokenController | `storePaymentMethod` |
| POST | `/v1/payment-methods/{id}/billing_details` | TokenController | `updateBillingDetails` |
| GET | `/v1/payment-methods/{id}/{ownerId?}/{ownerType?}` | TokenController | `getPaymentMethod` |
| POST | `/v1/payment-methods/{id}/inventory` | TokenController | `associateInventory` |
| POST | `/v1/payment-methods/{id}/token` | TokenController | `associateCardToken` |
| POST | `/v1/payment-methods/card` | TokenController | `addCardPaymentMethod` |
| POST | `/v1.0/hash` | HashController | `createHash` |

## 1.13 reporting-service

Python Flask-Smorest service. All blueprint routes are prefixed with `/datainsights/` (via Kong gateway). `API_VERSION` = `v1.1`.

### Dashboards (`v1.1/dashboards`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/dashboards` | Dashboards | dashboard.py |
| POST | `v1.1/dashboards` | Dashboards | dashboard.py |
| GET | `v1.1/dashboards/<int:dashboard_id>` | Dashboards | dashboard.py |
| PUT | `v1.1/dashboards/<int:dashboard_id>` | Dashboards | dashboard.py |
| DELETE | `v1.1/dashboards/<int:dashboard_id>` | Dashboards | dashboard.py |
| POST | `v1.1/dashboards/<int:dashboard_id>/visualizations` | Dashboards | dashboard.py |
| GET | `v1.1/dashboards/<int:dashboard_id>/visualizations/<int:visualization_id>` | Dashboards | dashboard.py |
| PUT | `v1.1/dashboards/<int:dashboard_id>/visualizations/<int:visualization_id>` | Dashboards | dashboard.py |
| DELETE | `v1.1/dashboards/<int:dashboard_id>/visualizations/<int:visualization_id>` | Dashboards | dashboard.py |
| GET | `v1.1/dashboards/<int:dashboard_id>/export` | Dashboards | dashboard.py |
| POST | `v1.1/dashboards/<int:dashboard_id>/export/async` | Dashboards | dashboard.py |
| GET | `v1.1/dashboards/<int:dashboard_id>/custom_cdfs` | Dashboards | dashboard.py |
| POST | `v1.1/dashboards/<int:dashboard_id>/custom_cdfs` | Dashboards | dashboard.py |
| GET | `v1.1/dashboards/<int:dashboard_id>/custom_cdfs/<int:custom_cdf_id>` | Dashboards | dashboard.py |
| DELETE | `v1.1/dashboards/<int:dashboard_id>/custom_cdfs/<int:custom_cdf_id>` | Dashboards | dashboard.py |
| PUT | `v1.1/dashboards/<int:dashboard_id>/custom_cdfs/<int:custom_cdf_id>` | Dashboards | dashboard.py |
| PUT | `v1.1/dashboards/<int:dashboard_id>/custom_cdfs/validate` | Dashboards | dashboard.py |
| GET | `v1.1/dashboards/<int:dashboard_id>/custom_field_cdfs` | Dashboards | dashboard.py |
| POST | `v1.1/dashboards/<int:dashboard_id>/custom_field_cdfs` | Dashboards | dashboard.py |
| PUT | `v1.1/dashboards/<int:dashboard_id>/custom_field_cdfs/validate` | Dashboards | dashboard.py |
| GET | `v1.1/dashboards/<int:dashboard_id>/custom_field_cdfs/<int:custom_field_cdf_id>` | Dashboards | dashboard.py |
| PUT | `v1.1/dashboards/<int:dashboard_id>/custom_field_cdfs/<int:custom_field_cdf_id>` | Dashboards | dashboard.py |
| DELETE | `v1.1/dashboards/<int:dashboard_id>/custom_field_cdfs/<int:custom_field_cdf_id>` | Dashboards | dashboard.py |
| GET | `v1.1/dashboards/<int:dashboard_id>/translations` | Dashboards | dashboard.py |
| PUT | `v1.1/dashboards/<int:dashboard_id>/translations/<locale>` | Dashboards | dashboard.py |
| DELETE | `v1.1/dashboards/<int:dashboard_id>/translations/<locale>` | Dashboards | dashboard.py |
| GET | `v1.1/dashboards/folders/<int:folder_id>/translations` | Dashboards | dashboard.py |
| PUT | `v1.1/dashboards/folders/<int:folder_id>/translations/<locale>` | Dashboards | dashboard.py |
| DELETE | `v1.1/dashboards/folders/<int:folder_id>/translations/<locale>` | Dashboards | dashboard.py |
| GET | `v1.1/dashboards/<int:dashboard_id>/source` | Dashboards | dashboard.py |
| GET | `v1.1/dashboards/<int:dashboard_id>/tags` | Dashboards | dashboard.py |
| POST | `v1.1/dashboards/<int:dashboard_id>/tags` | Dashboards | dashboard.py |
| DELETE | `v1.1/dashboards/<int:dashboard_id>/tags/<int:tag_id>` | Dashboards | dashboard.py |

### Reports (`v1.1/reports`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| POST | `v1.1/reports` | Reports | report.py |
| GET | `v1.1/reports` | Reports | report.py |
| GET | `v1.1/reports/explore` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>` | Reports | report.py |
| PUT | `v1.1/reports/<int:report_id>` | Reports | report.py |
| DELETE | `v1.1/reports/<int:report_id>` | Reports | report.py |
| POST | `v1.1/reports/<int:report_id>/clone` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/data` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/summary` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/export` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/properties` | Reports | report.py |
| POST | `v1.1/reports/query/convert` | Reports | report.py |
| POST | `v1.1/reports/query/data` | Reports | report.py |
| POST | `v1.1/reports/query/summary` | Reports | report.py |
| POST | `v1.1/reports/query/export` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/custom_cdfs` | Reports | report.py |
| POST | `v1.1/reports/<int:report_id>/custom_cdfs` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/custom_cdfs/<int:custom_cdf_id>` | Reports | report.py |
| DELETE | `v1.1/reports/<int:report_id>/custom_cdfs/<int:custom_cdf_id>` | Reports | report.py |
| PUT | `v1.1/reports/<int:report_id>/custom_cdfs/<int:custom_cdf_id>` | Reports | report.py |
| PUT | `v1.1/reports/<int:report_id>/custom_cdfs/validate` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/tags` | Reports | report.py |
| POST | `v1.1/reports/<int:report_id>/tags` | Reports | report.py |
| DELETE | `v1.1/reports/<int:report_id>/tags/<int:tag_id>` | Reports | report.py |
| GET | `v1.1/reports/filters/relative_dates` | Reports | report.py |
| GET | `v1.1/reports/limits` | Reports | report.py |
| GET | `v1.1/reports/formats` | Reports | report.py |
| GET | `v1.1/reports/formats/<string:format_type_id>` | Reports | report.py |
| GET | `v1.1/reports/search` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/charts` | Reports | report.py |
| POST | `v1.1/reports/<int:report_id>/charts` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/charts/<int:chart_id>` | Reports | report.py |
| PUT | `v1.1/reports/<int:report_id>/charts/<int:chart_id>` | Reports | report.py |
| DELETE | `v1.1/reports/<int:report_id>/charts/<int:chart_id>` | Reports | report.py |
| POST | `v1.1/reports/<int:report_id>/export/async` | Reports | report.py |
| POST | `v1.1/reports/query/export/async` | Reports | report.py |
| POST | `v1.1/reports/export/async` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/custom_field_cdfs` | Reports | report.py |
| POST | `v1.1/reports/<int:report_id>/custom_field_cdfs` | Reports | report.py |
| PUT | `v1.1/reports/<int:report_id>/custom_field_cdfs/validate` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/custom_field_cdfs/<int:custom_field_cdf_id>` | Reports | report.py |
| PUT | `v1.1/reports/<int:report_id>/custom_field_cdfs/<int:custom_field_cdf_id>` | Reports | report.py |
| DELETE | `v1.1/reports/<int:report_id>/custom_field_cdfs/<int:custom_field_cdf_id>` | Reports | report.py |
| POST | `v1.1/reports/calculated_column/validate` | Reports | report.py |
| GET | `v1.1/reports/<int:report_id>/dashboard` | Reports | report.py |

### Charts (`v1.1/charts`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/charts` | Chart | chart.py |
| GET | `v1.1/charts/search` | Chart | chart.py |

### Datasets (`v1.1/datasets`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/datasets` | Datasets | dataset.py |
| GET | `v1.1/datasets/explore` | Datasets | dataset.py |
| GET | `v1.1/datasets/<int:dataset_id>` | Datasets | dataset.py |
| GET | `v1.1/datasets/<string:dataset_name>` | Datasets | dataset.py |
| GET | `v1.1/datasets/<string:dataset_name>/<string:cdf>` | Datasets | dataset.py |
| GET | `v1.1/datasets/<int:dataset_id>/updated_at` | Datasets | dataset.py |
| GET | `v1.1/datasets/<int:dataset_id>/multi_levels` | Datasets | dataset.py |
| GET | `v1.1/datasets/<int:dataset_id>/multi_levels/<int:multi_level_id>` | Datasets | dataset.py |
| GET | `v1.1/datasets/<int:dataset_id>/<string:cdf>` | Datasets | dataset.py |
| GET | `v1.1/datasets/<int:dataset_id>/multi_levels/<int:multi_level_id>/<string:cdf>` | Datasets | dataset.py |
| GET | `v1.1/datasets/<int:dataset_id>/property_custom_fields` | Datasets | dataset.py |

### Folders (`v1.1/folders`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/folders` | Folders | folder.py |
| POST | `v1.1/folders` | Folders | folder.py |
| DELETE | `v1.1/folders/<int:id>` | Folders | folder.py |
| PUT | `v1.1/folders/<int:id>` | Folders | folder.py |
| GET | `v1.1/folders/<int:id>` | Folders | folder.py |
| POST | `v1.1/folders/<int:id>/reports` | Folders | folder.py |
| DELETE | `v1.1/folders/<int:id>/reports/<int:report_id>` | Folders | folder.py |

### Favorites (`v1.1/favorites`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/favorites` | Favorites | favorite.py |
| POST | `v1.1/favorites` | Favorites | favorite.py |
| GET | `v1.1/favorites/<int:id>` | Favorites | favorite.py |
| DELETE | `v1.1/favorites/<int:id>` | Favorites | favorite.py |
| PATCH | `v1.1/favorites/<int:id>` | Favorites | favorite.py |

### Hubs (`v1.1/hubs`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| POST | `v1.1/hubs` | Hubs | hub.py |
| GET | `v1.1/hubs` | Hubs | hub.py |
| GET | `v1.1/hubs/<int:hub_id>` | Hubs | hub.py |
| PUT | `v1.1/hubs/<int:hub_id>` | Hubs | hub.py |
| DELETE | `v1.1/hubs/<int:hub_id>` | Hubs | hub.py |
| GET | `v1.1/hubs/search` | Hubs | hub.py |
| POST | `v1.1/hubs/<int:hub_id>/cards` | Hubs | hub.py |
| GET | `v1.1/hubs/<int:hub_id>/cards/<int:card_id>` | Hubs | hub.py |
| PUT | `v1.1/hubs/<int:hub_id>/cards/<int:card_id>` | Hubs | hub.py |
| DELETE | `v1.1/hubs/<int:hub_id>/cards/<int:card_id>` | Hubs | hub.py |
| GET | `v1.1/hubs/<int:hub_id>/export` | Hubs | hub.py |
| POST | `v1.1/hubs/<int:hub_id>/export/async` | Hubs | hub.py |

### Tasks (`v1.1/tasks`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/tasks` | Tasks | task.py |
| GET | `v1.1/tasks/<string:id>` | Tasks | task.py |
| GET | `v1.1/tasks/token/<string:token>` | Tasks | task.py |

### Me (`v1.1/me`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/me` | Me | me.py |
| GET | `v1.1/me/properties` | Me | me.py |
| GET | `v1.1/me/policies` | Me | me.py |
| GET | `v1.1/me/permissions` | Me | me.py |
| GET | `v1.1/me/currencies` | Me | me.py |

### Property (`v1.1/property`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/property/settings` | Property | property.py |
| GET | `v1.1/property/settings/<string:name>` | Property | property.py |
| PUT | `v1.1/property/settings/<string:name>` | Property | property.py |

### Liveness (`v1.1/liveness`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/liveness` | Liveness | liveness.py |

### Health (`v1.1/health`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/health` | Health | health.py |

### Search (`v1.1/search`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/search` | Search | search.py |

### Entity Search (`v1.1/entities/search`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/entities/search` | EntitySearch | entity_search.py |

### Stock Tags (`v1.1/stock_tags`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/stock_tags` | StockTags | stock_tag.py |
| POST | `v1.1/stock_tags` | StockTags | stock_tag.py |
| GET | `v1.1/stock_tags/<int:stock_tag_id>` | StockTags | stock_tag.py |
| PUT | `v1.1/stock_tags/<int:stock_tag_id>` | StockTags | stock_tag.py |
| DELETE | `v1.1/stock_tags/<int:stock_tag_id>` | StockTags | stock_tag.py |

### Stock Hubs (`v1.1/stock_hubs`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| POST | `v1.1/stock_hubs` | StockHubs | stock_hub.py |
| GET | `v1.1/stock_hubs` | StockHubs | stock_hub.py |
| GET | `v1.1/stock_hubs/<int:stock_hub_id>` | StockHubs | stock_hub.py |
| PUT | `v1.1/stock_hubs/<int:stock_hub_id>` | StockHubs | stock_hub.py |
| DELETE | `v1.1/stock_hubs/<int:stock_hub_id>` | StockHubs | stock_hub.py |
| POST | `v1.1/stock_hubs/<int:stock_hub_id>/clone` | StockHubs | stock_hub.py |
| PUT | `v1.1/stock_hubs/<int:stock_hub_id>/rules` | StockHubs | stock_hub.py |
| GET | `v1.1/stock_hubs/search` | StockHubs | stock_hub.py |
| POST | `v1.1/stock_hubs/<int:stock_hub_id>/cards` | StockHubs | stock_hub.py |
| GET | `v1.1/stock_hubs/<int:stock_hub_id>/cards/<int:card_id>` | StockHubs | stock_hub.py |
| PUT | `v1.1/stock_hubs/<int:stock_hub_id>/cards/<int:card_id>` | StockHubs | stock_hub.py |
| DELETE | `v1.1/stock_hubs/<int:stock_hub_id>/cards/<int:card_id>` | StockHubs | stock_hub.py |
| GET | `v1.1/stock_hubs/<int:stock_hub_id>/export` | StockHubs | stock_hub.py |
| POST | `v1.1/stock_hubs/<int:stock_hub_id>/export/async` | StockHubs | stock_hub.py |

### Stock Reports (`v1.1/stock_reports`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| POST | `v1.1/stock_reports` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports` | StockReports | stock_report.py |
| PUT | `v1.1/stock_reports/<int:stock_report_id>` | StockReports | stock_report.py |
| DELETE | `v1.1/stock_reports/<int:stock_report_id>` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>` | StockReports | stock_report.py |
| PUT | `v1.1/stock_reports/<int:stock_report_id>/rules` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/data` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/summary` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/export` | StockReports | stock_report.py |
| POST | `v1.1/stock_reports/<int:stock_report_id>/query/summary` | StockReports | stock_report.py |
| POST | `v1.1/stock_reports/<int:stock_report_id>/query/data` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/search` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/explore` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/rules` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/rules/property_ids` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/rules/feature_ids` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/rules/country_codes` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/rules/property_types` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/revisions` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/revisions/<int:revision_id>` | StockReports | stock_report.py |
| POST | `v1.1/stock_reports/<int:stock_report_id>/query/export` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/custom_cdfs` | StockReports | stock_report.py |
| POST | `v1.1/stock_reports/<int:stock_report_id>/custom_cdfs` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/custom_cdfs/<int:custom_cdf_id>` | StockReports | stock_report.py |
| DELETE | `v1.1/stock_reports/<int:stock_report_id>/custom_cdfs/<int:custom_cdf_id>` | StockReports | stock_report.py |
| PUT | `v1.1/stock_reports/<int:stock_report_id>/custom_cdfs/<int:custom_cdf_id>` | StockReports | stock_report.py |
| PUT | `v1.1/stock_reports/<int:stock_report_id>/custom_cdfs/validate` | StockReports | stock_report.py |
| POST | `v1.1/stock_reports/<int:stock_report_id>/clone` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/charts` | StockReports | stock_report.py |
| POST | `v1.1/stock_reports/<int:stock_report_id>/charts` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/charts/<int:chart_id>` | StockReports | stock_report.py |
| PUT | `v1.1/stock_reports/<int:stock_report_id>/charts/<int:chart_id>` | StockReports | stock_report.py |
| DELETE | `v1.1/stock_reports/<int:stock_report_id>/charts/<int:chart_id>` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/folders` | StockReports | stock_report.py |
| POST | `v1.1/stock_reports/folders` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/folders/<int:folder_id>` | StockReports | stock_report.py |
| POST | `v1.1/stock_reports/folders/<int:folder_id>` | StockReports | stock_report.py |
| DELETE | `v1.1/stock_reports/folders/<int:folder_id>` | StockReports | stock_report.py |
| DELETE | `v1.1/stock_reports/folders/<int:folder_id>/<int:stock_report_id>` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/limits` | StockReports | stock_report.py |
| POST | `v1.1/stock_reports/<int:stock_report_id>/export/async` | StockReports | stock_report.py |
| POST | `v1.1/stock_reports/<int:stock_report_id>/query/export/async` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/stock_tags` | StockReports | stock_report.py |
| POST | `v1.1/stock_reports/<int:stock_report_id>/stock_tags` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/stock_tags/<int:stock_tag_id>` | StockReports | stock_report.py |
| DELETE | `v1.1/stock_reports/<int:stock_report_id>/stock_tags/<int:stock_tag_id>` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/translations` | StockReports | stock_report.py |
| PUT | `v1.1/stock_reports/<int:stock_report_id>/translations/<locale>` | StockReports | stock_report.py |
| DELETE | `v1.1/stock_reports/<int:stock_report_id>/translations/<locale>` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/folders/<int:folder_id>/translations` | StockReports | stock_report.py |
| PUT | `v1.1/stock_reports/folders/<int:folder_id>/translations/<locale>` | StockReports | stock_report.py |
| DELETE | `v1.1/stock_reports/folders/<int:folder_id>/translations/<locale>` | StockReports | stock_report.py |
| GET | `v1.1/stock_reports/<int:stock_report_id>/dashboard` | StockReports | stock_report.py |

### Schedules (`v1.1/schedules`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/schedules` | Schedules | schedule.py |
| POST | `v1.1/schedules` | Schedules | schedule.py |
| GET | `v1.1/schedules/<int:schedule_id>` | Schedules | schedule.py |
| PUT | `v1.1/schedules/<int:schedule_id>` | Schedules | schedule.py |
| DELETE | `v1.1/schedules/<int:schedule_id>` | Schedules | schedule.py |
| POST | `v1.1/schedules/<int:schedule_id>/run` | Schedules | schedule.py |

### Tags (`v1.1/tags`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/tags` | Tags | tag.py |
| POST | `v1.1/tags` | Tags | tag.py |
| DELETE | `v1.1/tags/<int:id>` | Tags | tag.py |
| PUT | `v1.1/tags/<int:id>` | Tags | tag.py |

### Dashboard Folders (`v1.1/dashboards/folders`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/dashboards/folders` | DashboardFolders | dashboard_folder.py |
| POST | `v1.1/dashboards/folders` | DashboardFolders | dashboard_folder.py |
| GET | `v1.1/dashboards/folders/<int:folder_id>` | DashboardFolders | dashboard_folder.py |
| PUT | `v1.1/dashboards/folders/<int:folder_id>` | DashboardFolders | dashboard_folder.py |
| DELETE | `v1.1/dashboards/folders/<int:folder_id>` | DashboardFolders | dashboard_folder.py |
| POST | `v1.1/dashboards/folders/<int:folder_id>/dashboards` | DashboardFolders | dashboard_folder.py |
| DELETE | `v1.1/dashboards/folders/<int:folder_id>/dashboards/<int:dashboard_id>` | DashboardFolders | dashboard_folder.py |

### Dashboard Tags (`v1.1/dashboards/tags`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/dashboards/tags` | DashboardTags | dashboard_tag.py |
| POST | `v1.1/dashboards/tags` | DashboardTags | dashboard_tag.py |
| GET | `v1.1/dashboards/tags/<int:tag_id>` | DashboardTags | dashboard_tag.py |
| PUT | `v1.1/dashboards/tags/<int:tag_id>` | DashboardTags | dashboard_tag.py |
| DELETE | `v1.1/dashboards/tags/<int:tag_id>` | DashboardTags | dashboard_tag.py |

### Explore (`v1.1/explore`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| POST | `v1.1/explore` | Explore | explore.py |

### Admin Dashboard Migration (`v1.1/admin/dashboards`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| POST | `v1.1/admin/dashboards/migrate` | AdminDashboardMigration | admin_dashboard_migration.py |
| GET | `v1.1/admin/dashboards/migrate/tasks/<string:id>` | AdminDashboardMigration | admin_dashboard_migration.py |

### Classic Reports (`v1.1/classic_reports`)

| HTTP Method | Route Path | Blueprint | View File |
|------------|-----------|-----------|-----------|
| GET | `v1.1/classic_reports/managers_reports/<string:report_name>` | ClassicReports | managers_report.py |
| POST | `v1.1/classic_reports/managers_reports/<string:report_name>/data` | ClassicReports | managers_report.py |
| POST | `v1.1/classic_reports/managers_reports/<string:report_name>/summary` | ClassicReports | managers_report.py |
| POST | `v1.1/classic_reports/managers_reports/<string:report_name>/export` | ClassicReports | managers_report.py |
| POST | `v1.1/classic_reports/managers_reports/<string:report_name>/picklist` | ClassicReports | managers_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/payment_reconciliation_report` | ClassicReports | payment_reconciliation_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/payment_reconciliation_report/data` | ClassicReports | payment_reconciliation_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/payment_reconciliation_report/summary` | ClassicReports | payment_reconciliation_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/payment_reconciliation_report/picklist` | ClassicReports | payment_reconciliation_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/group_rooms_control` | ClassicReports | group_rooms_control.py |
| POST | `v1.1/classic_reports/daily_activity_reports/group_rooms_control/data` | ClassicReports | group_rooms_control.py |
| GET | `v1.1/classic_reports/daily_activity_reports/group_rooms_control_occupancy` | ClassicReports | group_rooms_control.py |
| POST | `v1.1/classic_reports/daily_activity_reports/group_rooms_control_occupancy/data` | ClassicReports | group_rooms_control.py |
| POST | `v1.1/classic_reports/daily_activity_reports/group_rooms_control/picklist` | ClassicReports | group_rooms_control.py |
| GET | `v1.1/classic_reports/daily_activity_reports/no_show_report` | ClassicReports | no_show_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/no_show_report/data` | ClassicReports | no_show_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/no_show_report/summary` | ClassicReports | no_show_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/room_assignments_report` | ClassicReports | room_assignments.py |
| POST | `v1.1/classic_reports/daily_activity_reports/room_assignments_report/data` | ClassicReports | room_assignments.py |
| POST | `v1.1/classic_reports/daily_activity_reports/room_assignments_report/summary` | ClassicReports | room_assignments.py |
| POST | `v1.1/classic_reports/daily_activity_reports/room_assignments_report/picklist` | ClassicReports | room_assignments.py |
| GET | `v1.1/classic_reports/daily_activity_reports/cashier_report` | ClassicReports | cashier_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/cashier_summary_report` | ClassicReports | cashier_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/cashier_transactions_report` | ClassicReports | cashier_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/cashier_report/data` | ClassicReports | cashier_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/cashier_summary_report/data` | ClassicReports | cashier_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/cashier_transactions_report/data` | ClassicReports | cashier_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/cashier_report/picklist` | ClassicReports | cashier_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/departures_report` | ClassicReports | departures_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/departures_report/data` | ClassicReports | departures_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/departures_report/summary` | ClassicReports | departures_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/departures_report/picklist` | ClassicReports | departures_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/arrivals_report` | ClassicReports | arrivals_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/arrivals_report/data` | ClassicReports | arrivals_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/arrivals_report/summary` | ClassicReports | arrivals_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/arrivals_report/picklist` | ClassicReports | arrivals_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/account_balances` | ClassicReports | account_balances.py |
| POST | `v1.1/classic_reports/daily_activity_reports/account_balances/data` | ClassicReports | account_balances.py |
| POST | `v1.1/classic_reports/daily_activity_reports/account_balances/summary` | ClassicReports | account_balances.py |
| POST | `v1.1/classic_reports/daily_activity_reports/account_balances/picklist` | ClassicReports | account_balances.py |
| GET | `v1.1/classic_reports/daily_activity_reports/cancellation_report` | ClassicReports | cancellation_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/cancellation_report/data` | ClassicReports | cancellation_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/cancellation_report/summary` | ClassicReports | cancellation_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/in_house_report` | ClassicReports | in_house_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/in_house_report/data` | ClassicReports | in_house_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/in_house_report/summary` | ClassicReports | in_house_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/user_reconciliation_report` | ClassicReports | user_reconciliation_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/user_reconciliation_report/data` | ClassicReports | user_reconciliation_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/user_reconciliation_report/summary` | ClassicReports | user_reconciliation_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/user_reconciliation_report/picklist` | ClassicReports | user_reconciliation_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/daily_revenue_report` | ClassicReports | daily_revenue_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/daily_revenue_report/data` | ClassicReports | daily_revenue_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/daily_revenue_report/summary` | ClassicReports | daily_revenue_report.py |
| GET | `v1.1/classic_reports/daily_activity_reports/notes_report` | ClassicReports | notes_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/notes_report/data` | ClassicReports | notes_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/notes_report/summary` | ClassicReports | notes_report.py |
| POST | `v1.1/classic_reports/daily_activity_reports/notes_report/picklist` | ClassicReports | notes_report.py |
| GET | `v1.1/classic_reports/financial_reports/adjustments_report` | ClassicReports | adjustments_report.py |
| POST | `v1.1/classic_reports/financial_reports/adjustments_report/data` | ClassicReports | adjustments_report.py |
| POST | `v1.1/classic_reports/financial_reports/adjustments_report/summary` | ClassicReports | adjustments_report.py |
| POST | `v1.1/classic_reports/financial_reports/adjustments_report/picklist` | ClassicReports | adjustments_report.py |
| GET | `v1.1/classic_reports/daily_financial_report/daily_statistics` | ClassicReports | daily_financial.py |
| GET | `v1.1/classic_reports/daily_financial_report/occupancy_rate` | ClassicReports | daily_financial.py |
| GET | `v1.1/classic_reports/daily_financial_report/room_revenue` | ClassicReports | daily_financial.py |
| GET | `v1.1/classic_reports/daily_financial_report/room_revenue_14_days_forecast` | ClassicReports | daily_financial.py |
| GET | `v1.1/classic_reports/daily_financial_report/on_the_books_forecast` | ClassicReports | daily_financial.py |
| GET | `v1.1/classic_reports/financial_reports/commission_report` | ClassicReports | commission_report.py |
| POST | `v1.1/classic_reports/financial_reports/commission_report/data` | ClassicReports | commission_report.py |
| POST | `v1.1/classic_reports/financial_reports/commission_report/summary` | ClassicReports | commission_report.py |
| POST | `v1.1/classic_reports/financial_reports/commission_report/picklist` | ClassicReports | commission_report.py |
| GET | `v1.1/classic_reports/financial_reports/payment_ledger` | ClassicReports | payment_ledger.py |
| POST | `v1.1/classic_reports/financial_reports/payment_ledger/data` | ClassicReports | payment_ledger.py |
| POST | `v1.1/classic_reports/financial_reports/payment_ledger/summary` | ClassicReports | payment_ledger.py |
| POST | `v1.1/classic_reports/financial_reports/payment_ledger/picklist` | ClassicReports | payment_ledger.py |
| GET | `v1.1/classic_reports/financial_reports/transactions_report` | ClassicReports | transactions_report.py |
| POST | `v1.1/classic_reports/financial_reports/transactions_report/data` | ClassicReports | transactions_report.py |
| POST | `v1.1/classic_reports/financial_reports/transactions_report/summary` | ClassicReports | transactions_report.py |
| POST | `v1.1/classic_reports/financial_reports/transactions_report/picklist` | ClassicReports | transactions_report.py |
| GET | `v1.1/classic_reports/financial_reports/tax_report` | ClassicReports | tax_report.py |
| POST | `v1.1/classic_reports/financial_reports/tax_report/data` | ClassicReports | tax_report.py |
| POST | `v1.1/classic_reports/financial_reports/tax_report/summary` | ClassicReports | tax_report.py |
| POST | `v1.1/classic_reports/financial_reports/tax_report/picklist` | ClassicReports | tax_report.py |
| GET | `v1.1/classic_reports/production_reports/reservations_by_rate_plan_report` | ClassicReports | reservations_by_rate_plan_report.py |
| POST | `v1.1/classic_reports/production_reports/reservations_by_rate_plan_report/data` | ClassicReports | reservations_by_rate_plan_report.py |
| POST | `v1.1/classic_reports/production_reports/reservations_by_rate_plan_report/summary` | ClassicReports | reservations_by_rate_plan_report.py |
| POST | `v1.1/classic_reports/production_reports/reservations_by_rate_plan_report/picklist` | ClassicReports | reservations_by_rate_plan_report.py |
| GET | `v1.1/classic_reports/production_reports/adr` | ClassicReports | adr.py |
| GET | `v1.1/classic_reports/production_reports/adr/filter_values/<string:filter_name>` | ClassicReports | adr.py |
| GET | `v1.1/classic_reports/production_reports/adr/mappings/<string:mapping_name>` | ClassicReports | adr.py |
| GET | `v1.1/classic_reports/production_reports/channel_production_report` | ClassicReports | channel_production_report.py |
| POST | `v1.1/classic_reports/production_reports/channel_production_report/data` | ClassicReports | channel_production_report.py |
| POST | `v1.1/classic_reports/production_reports/channel_production_report/summary` | ClassicReports | channel_production_report.py |
| POST | `v1.1/classic_reports/production_reports/channel_production_report/picklist` | ClassicReports | channel_production_report.py |
| GET | `v1.1/classic_reports/production_reports/reservations_by_country_report` | ClassicReports | reservations_by_country_report.py |
| POST | `v1.1/classic_reports/production_reports/reservations_by_country_report/data` | ClassicReports | reservations_by_country_report.py |
| POST | `v1.1/classic_reports/production_reports/reservations_by_country_report/picklist` | ClassicReports | reservations_by_country_report.py |
| GET | `v1.1/classic_reports/production_reports/revpar` | ClassicReports | revpar.py |
| GET | `v1.1/classic_reports/production_reports/revpar/filter_values/<string:filter_name>` | ClassicReports | revpar.py |
| GET | `v1.1/classic_reports/production_reports/revpar/mappings/<string:mapping_name>` | ClassicReports | revpar.py |
| GET | `v1.1/classic_reports/production_reports/rooms_sold` | ClassicReports | rooms_sold_occupancy.py |
| GET | `v1.1/classic_reports/production_reports/rooms_sold/filter_values/<string:filter_name>` | ClassicReports | rooms_sold_occupancy.py |
| GET | `v1.1/classic_reports/production_reports/rooms_sold/mappings/<string:mapping_name>` | ClassicReports | rooms_sold_occupancy.py |
| GET | `v1.1/classic_reports/performance_analysis/bed_occupancy` | ClassicReports | bed_occupancy.py |
| POST | `v1.1/classic_reports/performance_analysis/bed_occupancy/data` | ClassicReports | bed_occupancy.py |
| GET | `v1.1/classic_reports/performance_analysis/room_occupancy` | ClassicReports | room_occupancy.py |
| POST | `v1.1/classic_reports/performance_analysis/room_occupancy/data` | ClassicReports | room_occupancy.py |
---

# 2. Frontend → API Route Calls

**Base URL Constants** (from `mfd-common/src/models/constants/urls.ts`):
- `API_BASE_URL` = runtime MFD API (e.g. `https://hotels.cloudbeds.com`)
- `API_BASE_ISLAND_URL` = runtime island API
- `API_REPORTING_URL` = same as API_BASE_URL
- `API_WHISTLE_URL` = Whistle messaging service
- `API_INTELLIGENCE_URL` = intelligence service
- `API_TAGS_URL` = `{API_BASE_ISLAND_URL}/attribute-tagging`
- `API_FISCAL_DOCUMENTS_URL` = `{API_BASE_ISLAND_URL}/fiscal-documents`
- `API_GROUP_PROFILE_URL` = `{API_BASE_ISLAND_URL}/group-profile`
- `API_ROOMING_LIST_URL` = `{API_BASE_ISLAND_URL}/rooming-list`
- `API_GUEST_REQUIREMENTS_URL` = runtime guest requirements URL

**API Version Constants** (from `mfd-common/src/libs/api/http/version.ts`):
- `AccountingIntegrationService` = `/accounting-integration/v1.1`
- `AccountingService` = `/accounting/v1.0`
- `Government` = `government/v1.0`
- `MarketingInsights` = `marketing-insights`
- `Imports` = `/import/v1`
- `Policies` = `/policies/v1`
- `Public` = `/api/v1.1`
- `Reporting` = `/datainsights/v1.1`
- `SmartPolicies` = `/smart-policies/v1`
- `AmplifyMetasearchConnector` = `amplify-metasearch-connector`
- `DisputeService` = `/disputes/v1`
- `PaymentsConfigurationService` = `/payments-configuration/v1.0`
- `PaymentsReportingService` = `/payments/reporting/v1.0`
- `Integrations` = `/integration/v1`
- `Amenities` = `/amenities/v1`
- `AgePolicy` = `/age-policy/v1`

---

## 2.1 Central API Definitions (mfd-common)

Source: `repos/mfd-common/src/libs/api/reactQuery/keys/`

### Query Keys

#### Accounting (`queries/accounting/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AccountingMappingSettings | `{ACCOUNTING_INTEGRATION_API_BASE_URL}/property/{PROPERTY_ID}/mapping-settings` |
| AccountingMappingSettingAccountMappings | `{ACCOUNTING_INTEGRATION_API_BASE_URL}/property/{PROPERTY_ID}/mapping-settings/{mappingSettingId}/account-mappings` |
| AccountingCheckConnection | `{ACCOUNTING_INTEGRATION_API_BASE_URL}/property/{PROPERTY_ID}/connection` |
| AccountingConnectUrl | `{ACCOUNTING_INTEGRATION_API_BASE_URL}/property/{PROPERTY_ID}/connection/url/{provider}` |
| AccountingBusinessAccounts | `{ACCOUNTING_INTEGRATION_API_BASE_URL}/property/{PROPERTY_ID}/business-accounts` |
| AccountingSyncStatus | `{ACCOUNTING_INTEGRATION_API_BASE_URL}/property/{PROPERTY_ID}/sync/status` |
| AccountingSyncHistory | `{ACCOUNTING_INTEGRATION_API_BASE_URL}/property/{PROPERTY_ID}/history` |
| AccountingSyncHistoryExport | `{ACCOUNTING_INTEGRATION_API_BASE_URL}/property/{PROPERTY_ID}/history/{historyId}/{type}` |
| AccountingCustomGeneralLedgerCodes | `{ACCOUNTING_API_BASE_URL}/custom-general-ledger-codes` |
| AccountingCustomTransactionCodes | `{ACCOUNTING_API_BASE_URL}/custom-transaction-codes` |
| AccountingAccountsReceivableLedgers | `{ACCOUNTING_API_BASE_URL}/accounts-receivable-ledgers` |
| AccountingAccountsReceivableLedger | `{ACCOUNTING_API_BASE_URL}/accounts-receivable-ledgers/{id}` |
| AccountingAccountsReceivableLedgerTransactions | `{ACCOUNTING_API_BASE_URL}/accounts-receivable-ledgers/{id}/transactions` |
| AccountingAccountsReceivableLedgersTotals | `{ACCOUNTING_API_BASE_URL}/accounts-receivable-ledgers/totals` |
| AccountingAccountsReceivableTransferTransaction | `{ACCOUNTING_API_BASE_URL}/accounts-receivable-ledgers/reservation/{reservationId}/balance-transfer` |
| AccountingTrialBalanceReport | `{ACCOUNTING_API_BASE_URL}/trial-balance/report` |
| AccountingTrialBalanceSummary | `{ACCOUNTING_API_BASE_URL}/trial-balance/report/summary` |
| AccountingTrialBalanceGuestLedger | `{ACCOUNTING_API_BASE_URL}/trial-balance/report/guest-ledger` |
| AccountingTrialBalanceLedgerBalance | `{ACCOUNTING_API_BASE_URL}/trial-balance/report/ledger-balance` |
| AccountingTrialBalanceConfiguration | `{ACCOUNTING_API_BASE_URL}/trial-balance/configuration` |
| AccountingTrialBalanceConfigurationStatus | `{ACCOUNTING_API_BASE_URL}/trial-balance/configuration/status` |
| AccountingTransactions | `{ACCOUNTING_API_BASE_URL}/transactions` |
| AccountingDepositsTransactions | `{ACCOUNTING_API_BASE_URL}/deposits/transactions` |
| AccountingDepositsBalance | `{ACCOUNTING_API_BASE_URL}/deposits/balance` |
| AccountingDepositTransactionAmounts | `{ACCOUNTING_API_BASE_URL}/deposits/transactions/{transactionId}/amounts` |
| AccountingNightAuditStatus | `/night_audit/status` |
| AccountingSourceBalance | `{ACCOUNTING_API_BASE_URL}/source-balances/{sourceKind}/{sourceId}` |
| ListFolioTransactions | `{ACCOUNTING_API_BASE_URL}/folios/transactions` |
| ListFolios | `{ACCOUNTING_API_BASE_URL}/folios` |
| ListFolioConfigurations | `{ACCOUNTING_API_BASE_URL}/folios/configurations` |
| GetFolioConfiguration | `{ACCOUNTING_API_BASE_URL}/folios/configurations/{id}` |
| GetFolioConfigurationSource | `{ACCOUNTING_API_BASE_URL}/folios/configurations/sources` |
| ListRoutingRules | `{ACCOUNTING_API_BASE_URL}/folios/rules` |
| FoliosBalanceSummary | `{ACCOUNTING_API_BASE_URL}/folios/summary` |

#### Activity (`queries/activity/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GetActivity | `/hotel/get_activity_log` |

#### Add-Ons (`queries/add-ons/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AddOns | `/associations/loader/addons` |

#### Age Policy (`queries/age-policy/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AgePolicies | `/age-policy/v1/policies` |
| AgeGroups | `/age-policy/v1/groups` |

#### Allotment Blocks (`queries/allotment-blocks/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GetAllotmentBlocks | `/allotment_blocks/find` |
| GetAllotmentBlock | `/allotment_blocks/find_one` |
| GetAllotmentBlockMatrix | `/allotment_blocks/matrix/find_one` |

#### Amenities (`queries/amenities/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AmenitiesCatalog | `/amenities/v1/catalogs/amenities` |
| AmenityCategoriesCatalog | `/amenities/v1/catalogs/categories` |
| PropertyAmenities | `/amenities/v1/properties/{propertyId}/amenities` |
| RoomAmenities | `/amenities/v1/properties/{propertyId}/rooms/{roomId}/amenities` |
| PropertyRoomsAmenities | `/amenities/v1/properties/{propertyId}/room-amenities` |
| PropertyLegacyAmenities | `/hotel/amenities/all` |

#### Amplify (`queries/amplify/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GetRevenueReservationChartData | `/amplify/getRevenueReservationsChartData` |
| GetRevenueReservationsMetaData | `/amplify/getRevenueReservationsMetaData` |
| GetMyAllocatorReservations | `/amplify/api/getMyAllocatorReservations` |

#### Attribute Tagging (`queries/attribute-tagging/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| Attributes | `{API_TAGS_URL}/attributes` |
| Tags | `{API_TAGS_URL}/tags?entityType={entityType}&entityId={entityId}` |
| BulkTags | `{API_TAGS_URL}/tags?filters={filters}` |

#### Availability (`queries/availability/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| Availability | `/connect/availability/get` |
| AvailabilitySummary | `/connect/availability/summary` |
| AvailabilityLogs | `/connect/availability/get_logs` |
| PriceDifferentials | `/connect/price_differentials/get` |

#### Booking Engine (`queries/booking-engine/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SettingsFind | `/booking_engine/settings/find` |
| WhitelistedDomains | `/booking_engine/whitelisteddomains/list` |

#### Cash Drawer (`queries/cash-drawer/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GetCashDrawerForClose | `/hotel/get_cash_drawers_for_close` |
| GetCashDrawerReport | `/hotel/get_cash_drawers_report` |
| GetCashDrawers | `/hotel/get_cash_drawers` |
| GetCashDrawerUser | `/hotel/get_user_cash_drawers` |
| GetClosedCashDrawerInfo | `/hotel/get_closed_cash_drawer_info` |
| GetOpenedCashDrawerInfo | `/hotel/get_opened_cash_drawer_info` |

#### Credit Cards (`queries/creditCards/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| CreditCardsList | `/connect/CreditCard/list` |
| CreditCardDetails | `/cc_passwords/get_credit_card_info` |
| CreditCardsFindByReservation | `/connect/CreditCard/findByReservation` |

#### Credit Meter (`queries/creditMeter/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| CreditMeterBalanceKey | `{API_WHISTLE_URL}/credit-service-requests/proxy/balance/cloudbeds/{companyId}` |
| CreditMeterBalanceByCycleIdKey | `{API_WHISTLE_URL}/credit-service-requests/proxy/balance/cloudbeds/{companyId}/{cycleId}` |
| CreditMeterInvoiceListKey | `{API_WHISTLE_URL}/credit-service-requests/proxy/invoice/cloudbeds/{companyId}?...` |
| CreditMeterInvoiceKey | `{API_WHISTLE_URL}/credit-service-requests/proxy/invoice/cloudbeds/{companyId}/?...` |
| ConvertCurrencyKey | `{API_WHISTLE_URL}/currency/convert?company={companyId}&sourceCurrency=...` |
| CreditMeterUsageListKey | `{API_WHISTLE_URL}/credit-service-requests/proxy/usage/cloudbeds/{propertyId}...` |
| CreditMeterCycleListKey | `{API_WHISTLE_URL}/credit-service-requests/proxy/cycle/cloudbeds/{propertyId}...` |

#### Currencies (`queries/currencies/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| CurrenciesList | `/currencies/find` |
| CurrencyAndDateTimeFormats | `/associations/loader/currencyAndDateTimeFormats` |

#### Custom Field (`queries/custom-field/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GetCustomFields | `/api/v1.3/getCustomFields` |

#### Dashboard (`queries/dashboard/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| DataInsightQueryData | `{API_REPORTING_URL}/datainsights/v1.1/reports/query/data?format=formatted&mode=Run` |
| DataInsightQueryDataRaw | `{API_REPORTING_URL}/datainsights/v1.1/reports/query/data?format=raw&mode=Run` |
| DataInsightQuerySummary | `{API_REPORTING_URL}/datainsights/v1.1/reports/query/summary?format=formatted&mode=Run` |
| DashboardSection | `/connect/dashboard/section` |
| DashboardStatus | `/mapi/dashboard/status` |
| DashboardOccupancy | `/mapi/dashboard/occupancy` |
| DashboardOverbookings | `/mapi/dashboard/overbookings` |
| DashboardReservations | `/mapi/dashboard/reservations` |
| DashboardReservationsBySection | `/mapi/dashboard/reservations/{section}` |
| DashboardForecastGraph | `/mapi/dashboard/forecast/graph` |
| DashboardForecastMatrix | `/mapi/dashboard/forecast/matrix` |
| DashboardForecastSummary | `/mapi/dashboard/forecast/summary` |

#### Data Imports (`queries/data-imports/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| getDataImportsList | `/import/v1/imports` |
| getDataImport | `/import/v1/imports/{id}` |
| getDataImportEntries | `/import/v1/imports/{id}/entries` |
| getDataImportTemplatesList | `/import/v1/templates` |
| getDataImportTemplate | `/import/v1/templates/{id}` |
| getDataImportTemplateFields | `/import/v1/templates/fields` |

#### Data Insights (`queries/data-insights/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| ReportingFavorites | `/datainsights/v1.1/favorites` |
| ReportingInsights | `/datainsights/v1.1/insights` |
| ReportingQueryData | `/datainsights/v1.1/reports/query/data` |
| StockReport | `/datainsights/v1.1/stock_reports` |
| StockReportSearch | `/datainsights/v1.1/stock_reports/search` |
| DefaultReport | `/datainsights/v1.1/reports` |
| DefaultReportSearch | `/datainsights/v1.1/reports/search` |
| DIHubs | `/datainsights/v1.1/hubs` |
| DICharts | `/datainsights/v1.1/charts` |
| DIChartsSearch | `/datainsights/v1.1/charts/search` |
| DIDatasets | `/datainsights/v1.1/datasets` |
| DITags | `/datainsights/v1.1/tags` |
| DIStockTags | `/datainsights/v1.1/stock_tags` |
| DIFavorites | `/datainsights/v1.1/favorites` |
| DITasks | `/datainsights/v1.1/tasks` |
| DIFolders | `/datainsights/v1.1/folders` |
| DIStockFolders | `/datainsights/v1.1/stock_reports/folders` |
| DIMePermissions | `/datainsights/v1.1/me/permissions` |
| DIMeCurrencies | `/datainsights/v1.1/me/currencies` |
| DIMeProperties | `/datainsights/v1.1/me/properties` |
| DIUpdatedAt | `/datainsights/v1.1/updated_at` |
| DIPerformanceAnalysisReport | `/datainsights/v1.1/classic_reports/performance_analysis` |
| DITaxSummaryReport | `/datainsights/v1.1/classic_reports/tax_summary` |
| DITaxSummaryReportDiscover | `/datainsights/v1.1/classic_reports/tax_summary/discover` |
| DIGovIntegrationStatusReport | `/datainsights/v1.1/classic_reports/gov_integration_status` |
| DIReportingQueryConvert | `/datainsights/v1.1/reports/query/convert` |

#### Distribution (`queries/distribution/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GetCloseouts | `/mapi/distribution/closeouts` |
| GetChannels | `/mapi/distribution/channels` |
| DistributionSettings | `/distribution/v1/settings` |

#### Documents (`queries/document/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GetFiles | `{publicApiVersion}/getFiles` |

#### Doorlocks (`queries/doorlocks/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| PropertyDoorlockSettings | `/doorlock/v1/settings/{propertyId}` |
| ReservationKeys | `/doorlock/v1/keys/{propertyId}` |

#### Emails (`queries/emails/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| EmailTemplates | `/associations/loader/emailTemplates` |
| EmailTemplateExtended | `/connect/emails/get_email_template_info` |

#### External Offers (`queries/external-offers/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| ExternalOffersGetOrders | `{API_BASE_URL}/external-offers/v1/orders` |

#### Fiscal Documents (`queries/fiscal-documents/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| FiscalDocuments | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents` |
| FiscalDocumentsDownload | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/{id}/download` |
| FiscalDocumentsTransactions | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/transactions` |
| FiscalDocumentsTransactionsSummary | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/transactions/summary` |
| FiscalDocumentsTransactionsSummaryForDocument | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/{documentId}/transactions/summary` |
| FiscalDocumentsTransactionsForDocument | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/{documentId}/transactions` |
| FiscalDocumentsConfigs | `{API_FISCAL_DOCUMENTS_URL}/configs` |
| FiscalDocumentsConfigsLogo | `{API_FISCAL_DOCUMENTS_URL}/configs/logo` |
| PreviewDocumentsConfigs | `{API_FISCAL_DOCUMENTS_URL}/configs/preview` |
| FiscalDocumentsFeatures | `{API_FISCAL_DOCUMENTS_URL}/property/features` |
| FiscalizationConsent | `{API_FISCAL_DOCUMENTS_URL}/fiscalization/consent` |
| FiscalizationRegistration | `{API_FISCAL_DOCUMENTS_URL}/fiscalization/registration` |
| FiscalizationRegistrationRules | `{API_FISCAL_DOCUMENTS_URL}/fiscalization/registration/rules?country={countryCode}` |
| FiscalDocumentsAllocationsTransactions | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/allocations/transactions` |
| FiscalDocumentsAllocationsSummary | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/allocations/summary` |
| FiscalDocumentsWithDiscrepanciesCount | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/discrepancies/summary` |
| FiscalDocumentsRules | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/rules` |

#### Folios (`queries/folios/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| ItemizedCharges | `/connect/receipt/search_transactions` |
| FoliosReservationSummary | `/connect/folios/reservation_summary` |
| RefundableTransactions | `/connect/reports/transactions_for_refund_modal` |
| HouseAccountTransactions | `/connect/reports/house_account_transactions` |
| Transactions | `/connect/reports/transactions_by_reservation` |
| FindReceipts | `/connect/receipt/find_receipts` |
| VoidReceipts | `/connect/receipt/void` |
| FolioConfigs | `/connect/folios/getConfigs` |
| FolioConfigsWithFiltersAndChannelConfigs | `/connect/folios/load_folio_configs` |
| FoliosList | `/connect/folios/find` |
| ReceiptTransactions | `/connect/receipt/search_transactions` |
| GroupTransactions | `/connect/reports/group_profile_transactions` |
| LegacyPrintGroupFolio | `/group_profiles/print_folio` |

#### Global Actions (`queries/global-actions/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| ReservationNotes | `/connect/reservations/get_reservation_notes` |

#### Government (`queries/government/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GovernmentHealth | `government/v1.0/health` |
| GovernmentAccommodationTypes | `government/v1.0/me/accommodation_types` |
| GovernmentValidateAccommodationTypes | `government/v1.0/configuration/ESP/arce/accommodation_types/validate` |
| GovernmentArceConfiguration | `government/v1.0/configuration/ESP/arce` |
| GovernmentArceHotelTypes | `government/v1.0/configuration/ESP/arce/hotel_types` |
| GovernmentArceApartmentTypes | `government/v1.0/configuration/ESP/arce/apartment_types` |
| GovernmentArceAccommodationCategories | `government/v1.0/configuration/ESP/arce/accommodation_categories` |
| GovernmentArceReports | `government/v1.0/reports/ESP/arce` |
| GovernmentExportArceReports | `government/v1.0/reports/ESP/arce/export` |
| GovernmentValidateArceReports | `government/v1.0/reports/ESP/arce/validate` |
| GovernmentSpainProvinces | `government/v1.0/reports/ESP/provinces` |

#### Group Housing (`queries/group-housing/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GroupProfilesFind | `/group_profiles/find` |
| GroupProfilesFindContacts | `/group_profiles/contacts/find` |
| GroupProfileSummaryFindOne | `/group_profiles/summary/find_one` |
| GroupProfilesFindOne | `/group_profiles/find_one` |
| GroupProfilesUnlinkable | `/group_profiles/reservations/unlinkable` |
| GroupProfilesLinkReservation | `/group_profiles/reservations/link` |
| GroupProfilesUnlinkReservation | `/group_profiles/reservations/unlink` |
| GroupProfilesRoutedSummary | `/group_profiles/transactions/routed_summary` |
| GroupProfilesFindRoomingListImports | `/group_profiles/findRoomingListImports` |
| GroupProfilesFindNotes | `/group_profiles/notes/find` |

#### Group Profile (`queries/group-profile/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GroupProfiles | `{API_GROUP_PROFILE_URL}/profiles` |
| GroupProfilesContacts | `{API_GROUP_PROFILE_URL}/contact-persons` |
| GroupProfile | `{API_GROUP_PROFILE_URL}/profiles/{id}` |
| GroupProfileNotes | `{API_GROUP_PROFILE_URL}/profiles/{id}/notes` |
| GroupProfileDocuments | `{API_GROUP_PROFILE_URL}/profiles/{id}/documents` |

#### Guest Experience (`queries/guest-experience/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| FlowRequestsCheckInStatus | `{API_WHISTLE_URL}/flows/requests/check-in/status` |
| Guests | `{API_WHISTLE_URL}/guests/guests/{guestId}` |
| GuestMessages | `{API_WHISTLE_URL}/guests/guests/{guestId}/messages` |
| Companies | `{API_WHISTLE_URL}/companies/companies/{propertyId}` |

#### Guest Requirements (`queries/guest-requirements/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GuestRequirements | `{API_BASE_URL}/guest-requirements/v1/requirements` |
| GuestRequirementsGetSettings | `{API_BASE_URL}/guest-requirements/v1/settings` |
| GuestRequirementsValidate | `{API_BASE_URL}/guest-requirements/v1/validate` |

#### Guests (`queries/guests/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| FindGuest | `/connect/guests/findOne` |
| FindGuestBaseInfo | `/connect/guests/findOneBaseInfo` |
| FindGuests | `/connect/guests/find` |
| FindDocuments | `/connect/guests/findDocuments` |
| FindNotes | `/connect/guests/findNotes` |
| FindReservations | `/connect/guests/findReservations` |
| GetGuestsFilters | `/connect/guests/filters` |
| GuestPiiField | `/hotel/get_customer_pii_field` |
| GuestStatuses | `/associations/loader/guestStatuses` |
| GuestProfiles | `/guest-profiles/v1/profiles` |
| GuestProfile | `/guest-profiles/v1/profiles/{profileId}` |
| GuestProfileCustomFields | `/guest-profiles/v1/profiles/{profileId}/custom-fields` |
| GuestProfileMerges | `/guest-profiles/v1/merges` |
| GuestProfileNote | `/guest-profiles/v1/profiles/{profileId}/notes/{noteId}` |
| GuestProfileNotes | `/guest-profiles/v1/profiles/{profileId}/notes` |
| GuestProfileReservations | `/guest-profiles/v1/profiles/{profileId}/reservations` |
| GuestProfileStats | `/guest-profiles/v1/profiles/{profileId}/stats` |

#### Hotel Data (`queries/hotel-data/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| HotelRootData | `/connect_data/{PROPERTY_ID}` |
| HotelData | `/hotel/get_content` |
| HotelMyallocatorData | `/hotel/get_ma_content` |
| HotelBillingPortalEnabledPackages | `/mapi/MapiProperty/getPropertyPackageNames/{PROPERTY_ID}` |

#### Housekeeping (`queries/housekeeping/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| HousekeepingList | `{publicApiVersion}/getHousekeepers` |
| HousekeepingStatus | `{publicApiVersion}/getHousekeepingStatus` |
| GetHousekeepingInspection | `/housekeeping/getHouseKeepingInspections` |
| GetShowCalendarHousekeeping | `/housekeeping/getShowCalendarHousekeepingSetting` |

#### Imports (`queries/imports/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| getTasksList | `/import/v1/tasks` |
| getTask | `/import/v1/tasks/{id}` |
| getTaskRecords | `/import/v1/tasks/{id}/records` |
| getTaskCsvFile | `/import/v1/tasks/{id}/download` |
| reprocessTaskRecords | `/import/v1/tasks/{id}/reprocess` |
| toggleTaskProcessing | `/import/v1/tasks/{id}/toggle-processing` |

#### Integrations (`queries/integrations/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| IntegrationsApps | `/connect/integrations/get_available_clients` |
| IntegrationsAppDetails | `/connect/integrations/get_client_details` |
| IntegrationsAppPropertySettings | `{publicApiVersion}/getAppPropertySettings` |
| IntegrationsClientDetails | `/connect/integrations/get_client_details` |
| IntegrationsConnectedClients | `/hotel_oauth/get_connected_clients` |
| IntegrationsEvents | `/integration/v1/events` |
| IntegrationsAppConnected | `/integration/v1/connected-applications` |

#### Intelligence (`queries/intelligence/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| Demand | `{API_INTELLIGENCE_URL}/Demand` |

#### Invoicing (`queries/invoicing/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| InvoiceDataForCreditNote | `/connect/invoices/getInvoiceDataForCreditNote` |
| OpenInvoice | `/connect/invoices/open_invoice` |
| DownloadReservationCreditNote | `/connect/invoices/downloadReservationCreditNote` |
| ReservationInvoices | `/connect/reservations/get_reservations_invoices` |
| ReservationInvoicesAndRecipients | `/connect/invoices/findInvoicesAndRecipients` |
| ReservationNonInvoicedTransactions | `/connect/invoices/findNonInvoicedTransactions` |
| InvoicingSetup | `/connect/invoices/findInvoiceSetup` |

#### Market Segmentation (`queries/market-segmentation/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| Segments | `/market-segmentation/v1/segments` |
| Groups | `/market-segmentation/v1/groups` |

#### Marketing Insights (`queries/marketing-insights/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GbpGetAccountLocations | `marketing-insights/gbp/getAccountLocations` |
| GbpSetAccountLocation | `marketing-insights/gbp/setAccountLocation` |
| RoiGetCommissionPercentages | `marketing-insights/roi/getCommissionPercentages` |
| AdUnitGetImages | `marketing-insights/adUnit/getImages` |
| CurrencyGetExchangeRate | `marketing-insights/currency/getExchangeRate` |
| BpGetPackagePrice | `marketing-insights/billingPortal/getPackagePrice` |
| ReputationMultiChannelGetReviews | `marketing-insights/reputation/getReviews` |
| ReputationGetSubscriptionTier | `marketing-insights/reputation/getSubscriptionTier` |
| ReputationGetChannelRatings | `marketing-insights/reputation/getChannelRatings` |
| ReputationGetPendingHostReviews | `marketing-insights/reputation/getPendingHostReviews` |
| ReputationSentimentResults | `marketing-insights/reputation/getSentimentAnalysisResult` |
| DudaGetSiteStatus | `marketing-insights/duda/getSiteStatus` |
| RetargetingGetManagedCampaign | `marketing-insights/retargeting/getManagedCampaign` |
| ReputationGetChannelLoginList | `marketing-insights/reputation/getChannelLoginList` |

#### Metasearch (`queries/metasearch/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SelfServeGetShareablePreviewURL | `amplify-metasearch-connector/selfServe/getShareablePreviewURL` |

#### MyAllocator API (`queries/myallocator-api/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| MaChannelStatuses | `getPropertyChannels` (MA API proxy) |
| MaGetChannels | `getChannels` |
| MaChannelMappings | `getChannelMappings` |
| MaChannelRooms | `getChannelRooms` |
| MaChannelRoomStaticContent | `getRoomStaticContent` |
| MaGetProperty | `getProperty` |
| MaPropertyStaticContent | `getPropertyStaticContent` |

#### MyAllocator (`queries/myallocator/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| MaAccountQuery | `/myallocator/account_query` |
| CreateMaSessionToken | `/myallocator/create_user_session_token` |
| MaRoomTypes | `/myallocator/getMaRoomTypes` |

#### Notifications (`queries/notifications/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| Notifications | `{API_BASE_URL}/user-notifications/v1/notifications` |

#### Occupancy (`queries/occupancy/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GetOccupancy | `{API_BASE_URL}/occupancy/v1/query` |

#### Organization (`queries/organization/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| FindOrganizationProperties | `/my_organization/properties/find` |
| FindOrganizationAdmins | `/my_organization/owners/find` |
| FindOrganizationOwner | `/my_organization/owners/findOrganizationOwner` |
| FindOrganizationMultiViewFeatures | `/organization/v1/organizations/{id}/settings` |

#### Payments (`queries/payments/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AllocatedPayments | `/payments/allocated_payments` |
| DeleteNewPaymentMethod | `/hotel/delete_new_payment_method` |
| GetCustomPaymentMethodsCRM | `/hotel/get_additional_payment_methods_crm` |
| GetPaymentMethods | `/payments/methods` |
| GetTaxesAndFees | `/connect/taxes_and_fees/get` |
| GetTaxesAndFeesPublic | `{publicApiVersion}/getTaxesAndFees?{query}` |
| GetICPlusData | `/connect/PaymentReports/ms_interchange` |
| InProgressPayments | `/payment/PaymentTransactions/getInProgressList` |
| InvoiceSetups | `/associations/loader/invoiceSetups` |
| PaymentActivityTable | `payment_activity_table` |
| PendingPayments | `/connect/payment/getPendingPayments` |
| TaxesAndFees | `/associations/loader/taxesAndFees` |
| TaxFeeTotalPrice | `/connect/ManualTaxFee/calculateTotal` |
| TerminalConnectionToken | `/payment/stripe/getTerminalConnectionToken` |
| TerminalList | `/connect/terminal/TerminalList` |
| PaymentProcessorConfiguration | `/payments-configuration/v1.0/property` |
| PaymentMethods | `/associations/loader/paymentMethods` |
| GetPaymentProcessing | `/payments/processing` |
| GetStripeAccountSession | `{PCS_BASE_URL}/property/{PROPERTY_ID}/stripe-session` |
| GetFinancingOffers | `{PCS_BASE_URL}/property/{PROPERTY_ID}/stripe-financing-offers` |
| GetPropertyPaymentConfiguration | `{PCS_BASE_URL}/property/{query}` |
| GetProcessorBanks | `{PCS_BASE_URL}/onboarding/processors/{processor}/banks` |
| GetProcessorConfiguration | `{DISPUTES_BASE_URL}/processor/{processor}/configuration` |
| GetDisputesTermsAccepted | `{DISPUTES_BASE_URL}/sla/{PROPERTY_ID}` |
| GetDisputeDetails | `{DISPUTES_BASE_URL}/disputes/{disputeId}` |
| GetPayoutList | `{PRS_BASE_URL}/reports/payouts/list` |
| GetPayoutDetails | `{PRS_BASE_URL}/reports/payouts/details` |
| GetMonthlyStatements | `{PRS_BASE_URL}/reports/monthly-statements/summary` |
| GetCardSummaryPayments | `{PRS_BASE_URL}/reports/monthly-statements/payments` |
| GetAmountFundedPayouts | `{PRS_BASE_URL}/reports/monthly-statements/payouts` |
| GrossRevenueData | `{PRS_BASE_URL}/reports/gross-revenue-data` |
| GetSmartPolicyCancellationPayments | `/connect/payment/getSmartPolicyCancellationPayments` |
| GetPropertyDetails | `{publicApiVersion}/getHotelDetails?propertyID={PROPERTY_ID}` |

#### Permissions (`queries/permissions/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| FeaturesAndPermissions | `/associations/loader/featuresAndPermissions` |
| PropertyConfiguration | `/properties/configuration` |

#### Preferences (`queries/preferences/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| UserPreference | `/preferences/v1/preferences` |

#### Products (`queries/products/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| ProductTotalPrice | `/products/getProductTotal` |
| Products | `/associations/loader/products` |

#### Properties (`queries/properties/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| PropertySwitcherInfo | `/connect/common/getPropertySwitcherInfo` |

#### Rate Plans (`queries/ratePlans/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| RatePlanPackages | `/associations/loader/packages` |
| RoomTypeRates | `/associations/loader/roomTypesRates` |

#### Reservations (`queries/reservations/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| CustomFields | `/associations/loader/customFields` |
| CustomerReservation | `/hotel/get_customer_reservation` |
| Dashboard | `/connect/dashboard` |
| GetChosenReservation | `/connect/reservations/get_chosen_reservations` |
| GetPrintConfirmationReservations | `/hotel/print_confirmation_reservations` |
| GetPrintRegistrationCard | `/hotel/regCardPdf` |
| GetPrintReservationFolio | `/connect/reservations/get_print_reservation_folio` |
| GetPrintReservations | `/connect/reservations/get_print_reservations` |
| Reservation | `/connect/reservations/get_reservation` |
| Reservations | `/connect/reservations/get_reservations` |
| ReservationsFind | `/reservations/find` |
| ReservationGuestDocuments | `/connect/guestReservations/findDocuments` |
| ReservationList | `/mapi/reservation/list` |
| ReservationSources | `{publicApiVersion}/getSources` |
| ReservationCustomPiiField | `/connect/reservations/get_custom_pii_field` |
| Sources | `/associations/loader/sources` |
| Commission | `/reservation/v1/reservations/{reservationId}/commission` |
| CalendarReservationSources | `/api/v1.3/getSources` |
| ReservationTerms | `/connect/channels/reservation_terms` |

#### Rooming List (`queries/rooming-list/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| RoomingListTemplates | `{API_ROOMING_LIST_URL}/templates` |
| RoomingListTemplate | `{API_ROOMING_LIST_URL}/templates/{id}` |
| RoomingListTemplateFields | `{API_ROOMING_LIST_URL}/templates/fields` |
| RoomingListImports | `{API_ROOMING_LIST_URL}/imports` |
| RoomingListImportsEntries | `{API_ROOMING_LIST_URL}/imports/{id}/entries` |
| RoomingListPublicLinks | `{API_ROOMING_LIST_URL}/links` |
| RoomingListPublicLink | `{API_ROOMING_LIST_URL}/links/{id}` |

#### Rooms (`queries/rooms/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| QueryFreeAccommodations | `/hotel/get_free_rooms` |
| QueryAccommodationsForEdit | `/hotel/get_available_rooms_for_edit` |
| GetReservationRoomDetails | `{publicApiVersion}/getReservationRoomDetails` |
| AccommodationTypes | `{publicApiVersion}/getRoomTypes` |
| GetAllRoomTypes | `/connect/roomtypes/find` |
| GetRoomType | `/connect/roomtypes/find_one` |
| RoomNames | `/associations/loader/roomNames` |
| RoomTypes | `/associations/loader/roomTypes` |
| RoomAreas | `/rooms/v1/{roomTypeId}/areas` |
| RoomBathrooms | `/rooms/v1/{roomTypeId}/bathrooms` |
| RoomLabels | `/rooms/v1/labels` |
| PropertyUnits | `/rooms/v1/units` |
| Unit | `/rooms/v1/units/{unitId}` |

#### Smart Policy (`queries/smart-policy/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SmartPolicy | `/v1/smart-policy` |
| PolicyCancellationConditions | `/policies/v1/types/cancellation/conditions` |
| PolicyCancellationActions | `/policies/v1/types/cancellation/actions` |
| PolicyNoShowActions | `/policies/v1/types/noshow/actions` |
| PolicyPrePayActions | `/policies/v1/types/prepay/actions` |
| SmartPolicies | `/smart-policies/v1/smart-policies` |
| SmartPolicyById | `/smart-policies/v1/{id}` |
| PolicyExceptions | `/smart-policies/v1/exceptions` |
| PolicyExceptionById | `/smart-policies/v1/exceptions/{id}` |
| EligibleRates | `/smart-policies/v1/exceptions/eligible-rates/search` |

#### Terms of Service (`queries/terms-of-service/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| CheckAmplifyTOSCriteria | `/connect/tos_agreement/check_amplify_tos_criteria` |

#### User (`queries/user/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| CurrentUser | `/mapi/user/curent` |
| UserHaveCcpViewPermission | `/cc_passwords/user_have_ccp_view_permission` |

---

### Mutation Keys

#### Accounting (`mutations/accounting/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AccountingPropertyMappingSetting | `{ACCOUNTING_INTEGRATION_API_BASE_URL}/property/{propertyId}/mapping-settings/{mappingSettingId}` |
| AccountingPropertyMappingSettingAccountMappings | `{ACCOUNTING_INTEGRATION_API_BASE_URL}/property/{propertyId}/mapping-settings/{mappingSettingId}/account-mappings` |
| AccountingSyncStart | `{ACCOUNTING_INTEGRATION_API_BASE_URL}/property/{PROPERTY_ID}/sync/start` |
| AccountingCustomGeneralLedgerCodes | `{ACCOUNTING_API_BASE_URL}/custom-general-ledger-codes` |
| AccountingCustomTransactionCodes | `{ACCOUNTING_API_BASE_URL}/custom-transaction-codes` |
| AccountingInitCustomTransactionCodes | `{ACCOUNTING_API_BASE_URL}/custom-transaction-codes/initialize` |
| AccountingAccountsReceivableLedgers | `{ACCOUNTING_API_BASE_URL}/accounts-receivable-ledgers` |
| AccountingAccountsReceivableLedgersBalanceTransfer | `{ACCOUNTING_API_BASE_URL}/accounts-receivable-ledgers/{accountId}/reservation/{reservationId}/balance-transfer` |
| AccountingAccountsReceivableGroupBalanceTransfer | `{ACCOUNTING_API_BASE_URL}/accounts-receivable-ledgers/{accountId}/group-profile/{groupProfileId}/balance-transfer` |
| AccountingTrialBalanceConfiguration | `{ACCOUNTING_API_BASE_URL}/trial-balance/configuration` |
| AccountingTrialBalanceConfigurationCalculate | `{ACCOUNTING_API_BASE_URL}/trial-balance/configuration/calculate` |
| AccountingDepositsTransfer | `{ACCOUNTING_API_BASE_URL}/deposits/transfer` |
| AccountingMoveTransactions | `{ACCOUNTING_API_BASE_URL}/folios/transactions/move` |
| AccountingRouteTransactions | `{ACCOUNTING_API_BASE_URL}/folios/transactions/route` |
| AccountingUnrouteTransactions | `{ACCOUNTING_API_BASE_URL}/folios/transactions/unroute` |
| AccountingNightAuditStart | `/night_audit/start` |
| AccountingFolios | `{ACCOUNTING_API_BASE_URL}/folios` |
| AccountingFolio | `{ACCOUNTING_API_BASE_URL}/folios/{id}` |
| SaveFolioConfiguration | `{ACCOUNTING_API_BASE_URL}/folios/configurations` |
| AccountingFolioConfiguration | `{ACCOUNTING_API_BASE_URL}/folios/configurations/{id}` |
| AssignFolioConfigurationSource | `{ACCOUNTING_API_BASE_URL}/folios/configurations/sources` |
| AccountingRoutingRule | `{ACCOUNTING_API_BASE_URL}/folios/rules` |

#### Age Policy (`mutations/age-policy/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AgePolicy | `/age-policy/v1/policies/{agePolicyId}` |
| AgeGroups | `/age-policy/v1/groups` |

#### Amenities (`mutations/amenities/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| PropertyAmenities | `/amenities/v1/properties/{propertyId}/amenities` |
| PropertyRoomsAmenities | `/amenities/v1/properties/{propertyId}/room-amenities` |
| RoomAmenities | `/amenities/v1/properties/{propertyId}/rooms/{roomTypeId}/amenities` |
| PropertyLegacyAmenitiesDelete | `/hotel/amenities/{amenityId}/delete` |
| RoomCustomAmenitiesDelete | `/amenities/v1/properties/{propertyId}/rooms/{roomTypeId}/custom-amenities` |

#### Amplify (`mutations/amplify/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GetWebsiteEditorLink | `/amplify/getWebsiteEditorLink` |

#### Attribute Tagging (`mutations/attribute-tagging/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| CreateAttribute | `{API_TAGS_URL}/attributes` |
| UpdateAttribute | `{API_TAGS_URL}/attributes/{id}` |
| DeleteAttribute | `{API_TAGS_URL}/attributes/{id}` |
| AttachTags | `{API_TAGS_URL}/tags` |
| DeleteTags | `{API_TAGS_URL}/tags` |
| DeleteTag | `{API_TAGS_URL}/tags/{id}` |

#### Availability (`mutations/availability/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SaveAvailabilityOverbooking | `/hotel/save_availability_overbooking` |
| SaveAvailability | `/connect/availability/set` |
| SavePriceDifferentials | `/connect/price_differentials/save` |
| ExportAvailability | `/connect/availability/export_xls_availability` |

#### Booking Engine (`mutations/booking-engine/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AddWhitelistedDomain | `/booking_engine/whitelisteddomains/add` |
| CreateImmersiveExperience | `/booking_engine/immersiveexperience/create` |
| DeleteWhitelistedDomain | `/booking_engine/whitelisteddomains/delete` |
| SettingsUpdate | `/booking_engine/settings/update` |

#### Cache (`mutations/cache/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SyncCache | `/hotel/sync_cache` |

#### Cash Drawer (`mutations/cash-drawer/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AccessOpenedCashDrawersEmails | `/hotel/access_open_drawers_emails` |
| AddCashDrawer | `/hotel/add_cash_drawer` |
| AddCashTransaction | `/hotel/add_cash_transaction` |
| OpenDrawer | `/hotel/open_drawer` |
| CloseDrawer | `/hotel/close_drawer` |
| SendCashierReportEmails | `/hotel/cashier_report_emails` |
| SendClosedCashDrawerEmail | `/hotel/closed_cash_drawer_email` |
| SetCashDrawerActiveState | `/hotel/set_cash_drawer_active_state` |
| SetCashDrawerStatus | `/hotel/set_cash_drawer_status` |
| UpdateCashDrawer | `/hotel/update_cash_drawer` |

#### Data Imports (`mutations/data-imports/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| createDataImportTemplate | `/import/v1/templates` |
| updateDataImportTemplate | `/import/v1/templates/{id}` |
| patchDataImportTemplate | `/import/v1/templates/{id}` |
| duplicateDataImportTemplate | `/import/v1/templates/{id}/duplicate` |
| deleteDataImportTemplate | `/import/v1/templates/{id}` |
| uploadDataImport | `/import/v1/imports/upload` |
| remapDataImport | `/import/v1/imports/{id}/remap` |
| saveDataImportEntries | `/import/v1/imports/{id}/entries` |
| validateDataImport | `/import/v1/imports/{id}/validate` |
| submitDataImport | `/import/v1/imports/{id}/submit` |
| reviewDataImport | `/import/v1/imports/{id}/review` |
| deleteDataImport | `/import/v1/imports/{id}` |

#### Data Insights (`mutations/data-insights/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| DIHubs | `/datainsights/v1.1/hubs` |
| DIFavorites | `/datainsights/v1.1/favorites` |

#### Distribution (`mutations/distribution/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SaveCloseout | `/mapi/distribution/closeouts` |
| DeleteCloseout | `/hotel/delete_closeout` |
| DistributionSettings | `/distribution/v1/settings` |
| MyAllocatorProxy | `/distribution/v1/myallocator/proxy` |

#### Doorlocks (`mutations/doorlocks/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| InvalidateReservationKey | `/doorlock/v1/keys/{id}` |
| ReservationKeys | `/doorlock/v1/keys` |

#### Emails (`mutations/emails/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SendComposedEmail | `/connect/emails/send_composed_email` |
| SendComposedReservationEmail | `/hotel/send_email_confirmation_reservations` |

#### Files (`mutations/files/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| DeleteFile | `/fileuploader/fileDelete` |

#### Fiscal Documents (`mutations/fiscal-documents/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| CreateFiscalDocument | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents` |
| CreateInvoice | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/invoice` |
| PreviewInvoice | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/invoice/preview` |
| CreateProFormaInvoice | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/pro-forma-invoice` |
| PreviewProFormaInvoice | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/pro-forma-invoice/preview` |
| CreateCreditNote | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/credit-note` |
| PreviewCreditNote | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/credit-note/preview` |
| RectifyInvoice | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/rectify-invoice` |
| PreviewRectifyInvoice | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/rectify-invoice/preview` |
| CreateReceipt | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/receipt` |
| CreateSimpleReceipt | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/simple-receipt` |
| AllocateReceipt | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/receipt/allocate-payment` |
| VoidReceipt | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/receipts/{receiptId}/void` |
| UpdateFiscalDocument | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/{id}` |
| UpdateFiscalDocumentConfig | `{API_FISCAL_DOCUMENTS_URL}/configs/{documentKind}` |
| UploadFiscalDocumentLogo | `{API_FISCAL_DOCUMENTS_URL}/configs/logo` |
| DeleteFiscalDocumentLogo | `{API_FISCAL_DOCUMENTS_URL}/configs/logo` |
| EmailFiscalDocument | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/{id}/email` |
| UpdateProFormaInvoiceStatus | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/pro-forma-invoice/{id}/status` |
| GenerateSettlement | `{API_FISCAL_DOCUMENTS_URL}/fiscal-documents/{advanceInvoiceId}/settlement` |
| ExportFolio | `{API_FISCAL_DOCUMENTS_URL}/folios/export` |

#### Folios (`mutations/folios/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AddRoomRevenueToFolio | `/hotel/add_room_revenue` |
| AddTaxesFeesToFolio | `/hotel/add_new_fee_or_tax` |
| AdjustCharge | `/hotel/add_new_adjust` |
| AllocateItemizedChargeTransactions | `/connect/receipt/allocate_transactions` |
| CancelScheduledPayment | `/hotel/cancel_scheduled_payment` |
| ChangeFolioGroupProfileConfig | `/connect/folios/changeGroupProfileConfig` |
| ChangeFolioReservationConfig | `/connect/folios/changeReservationConfig` |
| DeleteFolio | `/connect/folios/deleteFolio` |
| MoveTransactions | `/connect/folios/move_transactions` |
| MoveTransactionsByTypes | `/connect/folios/move_transactions_by_types` |
| RouteTransactionsToGroupProfile | `/connect/folios/route_transactions` |
| RouteTransactionsToGroupProfileByTypes | `/connect/folios/route_transactions_by_types` |
| SaveFolio | `/connect/folios/saveFolio` |
| EmailReservationFolio | `/connect/reservations/send_email_reservation_folio` |
| EmailGroupFolio | `/group_profiles/email/send_folio` |
| UnrouteTransactionsFromGroupProfile | `/connect/folios/unroute_transactions` |
| VoidAddonTransaction | `/connect/addons/void` |
| VoidChargeAdjustmentTransaction | `/hotel/void_adjustment` |
| VoidPaymentTransaction | `/hotel/void_payment` |
| VoidProductTransaction | `/hotel/delete_additional_product` |
| VoidReceipts | `/connect/receipt/void` |
| VoidRoomRevenueTransaction | `/hotel/delete_room_revenue_transaction` |
| VoidTaxFeeTransaction | `/hotel/void_fee_or_tax_transaction` |
| AllocateTransactions | `/connect/receipt/allocate_transactions` |

#### Global Actions (`mutations/global-actions/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AddReservationNote | `/connect/notes/add_reservation_note` |
| UpdateReservationNote | `/connect/notes/update_reservation_note` |
| ArchiveReservationNote | `/connect/notes/archive_reservation_note` |
| RestoreReservationNote | `/connect/notes/restore_reservation_note` |

#### Group Housing (`mutations/group-housing/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| CreateGroupProfile | `/group_profiles/create` |
| DeleteGroupProfile | `/group_profiles/delete` |
| UpdateGroupProfile | `/group_profiles/update` |
| DeleteAllotmentBlocks | `/allotment_blocks/delete` |
| ReleaseAllotmentBlockInventory | `/allotment_blocks/inventories/release_one` |
| CreateGroupProfileNote | `/group_profiles/notes/create` |
| DeleteGroupProfileNote | `/group_profiles/notes/delete` |
| UpdateGroupProfileNote | `/group_profiles/notes/update` |
| DeleteAllotmentBlockNote | `/allotment_blocks/notes/delete` |

#### Group Profile (`mutations/group-profile/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GroupProfiles | `{API_GROUP_PROFILE_URL}/profiles` |
| UpdateProfile | `{API_GROUP_PROFILE_URL}/profiles/{id}` |
| GroupProfilesContacts | `{API_GROUP_PROFILE_URL}/contact-persons` |
| GroupProfilesPersons | `{API_GROUP_PROFILE_URL}/profiles/{id}/persons` |
| GroupProfileNotes | `{API_GROUP_PROFILE_URL}/profiles/{id}/notes` |
| GroupProfileDocuments | `{API_GROUP_PROFILE_URL}/profiles/{id}/documents` |

#### Guest Experience (`mutations/guest-experience/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SendMessage | `{API_WHISTLE_URL}/conversations/message` |
| MarkConversationsAsRead | `{API_WHISTLE_URL}/guests/guests/{guestId}/conversations` |
| SendTypingEvent | `{API_WHISTLE_URL}/guests/guests/{guestId}/typing` |

#### Guest Requirements (`mutations/guest-requirements/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| ValidateGuestRequirements | `{API_GUEST_REQUIREMENTS_URL}/validate` |
| UpdateGuestRequirementsSettings | `{API_GUEST_REQUIREMENTS_URL}/settings` |

#### Guest Notes (`mutations/guestNotes/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AddGuestNote | `/connect/guestReservations/addNote` |
| ArchiveGuestNote | `/connect/guestReservations/archiveNote` |
| RestoreGuestNote | `/connect/guestReservations/restoreNote` |
| UpdateGuestNote | `/connect/guestReservations/updateNote` |

#### Guests (`mutations/guests/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| DisablePromoContent | `/connect/guests/disablePromoContent` |
| SetGuestStatus | `/connect/guests/setStatus` |
| SeparateAndUpdateGuest | `/connect/guests/updateOne` |
| UpdateGuestPhoto | `/connect/guests/updatePhoto` |
| UpdateReservationGuest | `/connect/guestReservations/updateOne` |
| GuestProfile | `/guest-profiles/v1/profiles/{profileId}` |
| GuestProfileArchiveNote | `/guest-profiles/v1/profiles/{profileId}/notes/{noteId}/archive` |
| GuestProfileCreateNote | `/guest-profiles/v1/profiles/{profileId}/notes` |
| GuestProfileMerge | `/guest-profiles/v1/merges` |
| GuestProfilePhoto | `/guest-profiles/v1/profiles/{profileId}/photo` |
| GuestProfileRestoreNote | `/guest-profiles/v1/profiles/{profileId}/notes/{noteId}/restore` |
| GuestProfileUnmerge | `/guest-profiles/v1/merges/{mergeId}/unmerge` |
| GuestProfileUpdateNote | `/guest-profiles/v1/profiles/{profileId}/notes/{noteId}` |

#### Housekeeping (`mutations/housekeeping/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| UpdateHousekeepingSettings | `/housekeeping/updateCalendarHousekeepingSetting` |
| UpdateHousekeepingInspections | `/housekeeping/editHouseKeepingInspections` |
| SaveHousekeeper | `/housekeeping/saveHousekeeper` |
| DeleteHousekeeper | `/housekeeping/removeHouseKeeper` |
| ExportHousekeepingInspections | `/housekeeping/houseKeepersInspectionsExport` |

#### Imports (`mutations/imports/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| createImportTask | `/import/v1/tasks` |
| createChildImportTask | `/import/v1/tasks/{id}` |

#### Integrations (`mutations/integrations/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| IntegrationsSaveAppPropertySettings | `{publicApiVersion}/postBulkAppPropertySettings` |
| IntegrationsIssueInvoice | `/connect/integrations/generateInvoice` |
| FactIntegrationIssueInvoice | `/connect/fact/issueInvoice` |
| FactIntegrationVoidInvoice | `/connect/fact/issueCreditNote` |
| IntegrationsEventUpdate | `/integration/v1/events/{id}` |
| IntegrationsEventRetry | `/integration/v1/events/{id}/retry` |

#### Invoicing (`mutations/invoicing/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| CreateReservationInvoiceLegacy | `/connect/invoices/invoicing_reservation` |
| EmailInvoices | `/connect/invoices/emailInvoice` |
| GenerateCreditNote | `/connect/invoices/createReservationCreditNote` |
| RequestInvoiceCancel | `/connect/invoices/requestInvoiceCancel` |
| UpdateInvoiceSetup | `/connect/invoices/updateInvoiceSetup` |
| CreateReservationInvoice | `/connect/invoices/createReservationInvoice` |

#### Language (`mutations/language/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SetUserLanguage | `/hotel/set_user_language` |

#### Marketing Insights (`mutations/marketing-insights/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| GbpGetPerformanceMetrics | `marketing-insights/gbp/getPerformanceMetrics` |
| GbpGetAccountLocations | `marketing-insights/gbp/getAccountLocations` |
| GbpGetReplySuggestion | `marketing-insights/gbp/getReplySuggestion` |
| GbpGetReviews | `marketing-insights/gbp/getReviews` |
| GbpSaveReviewReply | `marketing-insights/gbp/saveReply` |
| GbpSetAccountLocation | `marketing-insights/gbp/setAccountLocation` |
| GbpSubscribeToReputation | `marketing-insights/gbp/subscribe` |
| GbpUnauthorize | `marketing-insights/gbp/unauthorize` |
| PccGetPriceCompetitiveness | `marketing-insights/pcc/getPriceCompetitiveness` |
| RetargetingGetCampaign | `marketing-insights/retargeting/getCampaign` |
| RetargetingCreateCampaign | `marketing-insights/retargeting/createCampaign` |
| RetargetingGetUpdateCampaign | `marketing-insights/retargeting/updateCampaign` |
| RetargetingGetAdSuggestions | `marketing-insights/retargeting/getAdSuggestions` |
| EngagementGetCampaignStats | `marketing-insights/engagement/getCampaignStats` |
| RetargetingAddAccountCredits | `marketing-insights/retargeting/addAccountCredits` |
| RetargetingUpdateManagedCampaign | `marketing-insights/retargeting/updateManagedCampaign` |
| ReputationMultiChannelSaveReply | `marketing-insights/reputation/saveReply` |
| ReputationMultiChannelSyncHistoricalReviews | `marketing-insights/reputation/syncHistoricalReviews` |
| ReputationMultiChannelSubmitReview | `marketing-insights/reputation/submitReview` |
| ReputationGetReviewSuggestion | `marketing-insights/reputation/getReviewSuggestion` |
| MisAuditLogCreate | `marketing-insights/auditLog/create` |
| PMaxGetSitelinkSuggestions | `marketing-insights/pmax/getSitelinkSuggestions` |
| ImageEvaluation | `marketing-insights/image/evaluate` |
| DudaPrepareContent | `marketing-insights/duda/prepareContent` |
| DudaCreateSiteWithAI | `marketing-insights/duda/createSiteWithAI` |
| ReputationGetGuestReviewRatingTrend | `marketing-insights/reputation/getGuestReviewRatingTrend` |
| ReputationSaveFeedback | `marketing-insights/reputation/saveReputationFeedback` |
| ReputationUpdateChannelLogin | `marketing-insights/reputation/updateChannelLogin` |
| ReputationDeleteReviews | `marketing-insights/reputation/deleteReviews` |
| ReputationExportReviews | `marketing-insights/reputation/exportReviews` |

#### Metasearch (`mutations/metasearch/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| MetasearchCreateCampaign | `amplify-metasearch-connector/selfServe/createCampaign` |
| MetasearchGetCampaign | `amplify-metasearch-connector/selfServe/getCampaign` |
| MetasearchUpdateCampaign | `amplify-metasearch-connector/selfServe/updateCampaign` |
| MetasearchAddAccountCredits | `amplify-metasearch-connector/selfServe/addAccountCredits` |
| MetasearchGetSitelinkSuggestions | `amplify-metasearch-connector/selfServe/getSitelinkSuggestions` |
| MetasearchGetTextSuggestions | `amplify-metasearch-connector/selfServe/getTextSuggestions` |
| MetasearchAuditLogCreate | `amplify-metasearch-connector/auditLog/create` |

#### MyAllocator API (`mutations/myallocator-api/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| DisableChannel | `disableChannel` (MA API proxy) |

#### MyAllocator (`mutations/myallocator/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SaveMaLiveStatus | `/myallocator/save_ma_live_status` |
| InventoryCompare | `/myallocator/inventory_compare` |
| BookingComImport | `/test/BookingComImport` |

#### Organization (`mutations/organization/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| ChangeOrganizationOwner | `/my_organization/owners/changeOrganizationOwner` |
| UpdateOrganizationFeature | `/associations/manage_associations/updateFeature` |
| UpdateOrganizationMultiViewFeatures | `/organization/v1/organizations/{id}/settings` |

#### Payments (`mutations/payments/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AddCreditCard | `/connect/CreditCard/add` |
| ImportCreditCardToReservation | `/connect/CreditCard/importToReservation` |
| AddPayment | `/connect/payment/add` |
| AddPaymentLegacy | `/hotel/add_new_payment` |
| ActivateTaxesFees | `/connect/taxes_and_fees/activate` |
| AddNewPaymentMethod | `/hotel/add_new_payment_method` |
| AddPaymentsOptions | `/hotel/add_payments_options` |
| AddTaxesFees | `/connect/taxes_and_fees/save` |
| CalculatePaymentFees | `/connect/payment/calculate_payment_fees` |
| ChangeStatusAdditionalPaymentMethod | `/hotel/change_status_additional_payment_method` |
| DeleteNewPaymentMethod | `/hotel/delete_new_payment_method` |
| DeletePaymentsHotels | `/hotel/delete_payments_hotels` |
| DeleteTaxesFees | `/connect/taxes_and_fees/deactivate` |
| EditCreditCard | `/hotel/edit_credit_card` |
| HasActiveReservations | `/hotel/has_active_reservations` |
| TerminalPaymentConfirmation | `/payment/stripe/terminal` |
| PaymentMethodsBaseUrl | `/payments/methods` |
| RefundAllocatedPayments | `/payments/refund_allocated_payments` |
| SaveAllocatedPayments | `/payments/save_allocated_payments` |
| SaveCreditCard | `/hotel/save_credit_card` |
| UpdateBankTransfer | `/hotel/update_bank_transfer` |
| AcceptDispute | `/payments/accept_dispute` |
| CounterDispute | `/payments/counter_dispute` |
| UpdateDisputeDetails | `/payments/dispute_details` |
| GetDisputeList | `/payments/dispute_list` |
| CreatePayByLinkV2 | `/payments/v2/pay-by-link` |
| UpdatePaymentProcessing | `/payments/processing` |
| CreatePayByLink | `/connect/PayByLink/create` |
| SubmitOnboarding | `{PCS_BASE_URL}/property/onboard` |
| AcceptDisputeTerms | `{DISPUTES_BASE_URL}/sla/{PROPERTY_ID}` |

#### PIE (`mutations/pie/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| CheckPieConnection | `/pie/triggers/check_pie_connection` |

#### Preferences (`mutations/preferences/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SaveUserPreferences | `/preferences/v1/preferences` |

#### Products (`mutations/products/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AddProductToFolio | `/hotel/add_new_product` |

#### Reservations (`mutations/reservations/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| ActionOnChosenReservations | `/connect/reservations/action_on_chosen_reservations` |
| AddReservationDocs | `/hotel/add_reservation_docs` |
| AddReservationGuestDocs | `/connect/guestReservations/uploadDocuments` |
| DeleteReservation | `/connect/reservations/delete_reservation` |
| DeleteReservationDoc | `/hotel/remove_reservation_doc` |
| DeleteReservationGuestDoc | `/connect/guestReservations/deleteDocument` |
| SaveAccommodationNumber | `/hotel/save_room_number` |
| SetReservationStatus | `/connect/reservations/set_reserva_status` |
| ToggleAccommodationStatus | `/hotel/in_house_room` |
| UpdateAccommodationGuest | `/hotel/update_accomodations_guest` |
| UpdateArrivalTime | `/connect/reservations/update_arrival_time` |
| UpdateReservation | `/connect/reservations/update_reservation` |
| UpdateReservationTerms | `/hotel/update_reserva_terms` |
| SaveCustomField | `/hotel/edit_custom_fields` |
| SetAssignedGuest | `/hotel/set_assigned_guest` |
| UpdateRoomsRelations | `/hotel/update_rooms_relations` |

#### Rooming List (`mutations/rooming-list/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| RoomingListTemplates | `{API_ROOMING_LIST_URL}/templates` |
| RoomingListTemplate | `{API_ROOMING_LIST_URL}/templates/{id}` |
| RoomingListTemplateDuplicate | `{API_ROOMING_LIST_URL}/templates/{id}/duplicate` |
| RoomingListImports | `{API_ROOMING_LIST_URL}/imports` |
| RoomingListImport | `{API_ROOMING_LIST_URL}/imports/{id}` |
| RoomingListImportsEntries | `{API_ROOMING_LIST_URL}/imports/{id}/entries` |
| RoomingListPublicLinks | `{API_ROOMING_LIST_URL}/links` |
| RoomingListPublicLink | `{API_ROOMING_LIST_URL}/links/{id}` |
| RoomingListPublicLinkRevoke | `{API_ROOMING_LIST_URL}/links/{id}/revoke` |

#### Rooms (`mutations/rooms/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| RoomAssign | `{publicApiVersion}/postRoomAssign` |
| RoomTypesReorder | `/connect/roomtypes/reorder` |
| RoomTypesUpdate | `/connect/roomtypes/update` |
| RoomTypesCreate | `/connect/roomtypes/create` |
| RoomTypeDelete | `/connect/roomtypes/delete` |
| RoomAreas | `/rooms/v1/{roomTypeId}/areas` |
| UpdateUnit | `/rooms/v1/units/{unitId}` |
| RoomBathrooms | `/rooms/v1/{roomTypeId}/bathrooms` |

#### Segments (`mutations/segments/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| Segments | `/market-segmentation/v1/segments` |
| Groups | `/market-segmentation/v1/groups` |

#### Smart Policy (`mutations/smart-policy/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SmartPolicy | `/v1/smart-policy` |
| SmartPolicies | `/smart-policies/v1/smart-policies` |
| SmartPolicyById | `/smart-policies/v1/{id}` |
| PolicyExceptions | `/smart-policies/v1/exceptions` |
| PolicyExceptionById | `/smart-policies/v1/exceptions/{id}` |

#### Terms of Service (`mutations/terms-of-service/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| AcceptTosAgreement | `/connect/tos_agreement/accept` |
| isTosAccepted | `/connect/tos_agreement/is_accepted` |

#### User (`mutations/user/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| ChangePassword | `/identity/changePassword` |
| ResetMfa | `/identity/resetMfa` |
| ResetCcPassord | `/cc_passwords/reset_cc_pass` |
| UpdateAccountProfile | `/hotel/update_account_profile` |

#### Welcome Setup (`mutations/welcome-setup/index.ts`)
| Key Name | Endpoint URL |
|----------|-------------|
| SaveWelcomeSetup | `/hotel/set_setup_guide` |

---

## 2.2 Service Class Endpoints (mfd-core)

Source: `repos/mfd-core/src/services/`

### PaymentsService
| Property Name | Endpoint URL |
|--------------|-------------|
| addPayment | `/connect/payment/add` |
| readPayment | `/connect/payment/read` |
| allocatedPayments | `/payments/allocated_payments` |
| saveAllocatedPayments | `/payments/save_allocated_payments` |
| refundAllocatedPayments | `/payments/refund_allocated_payments` |
| houseRefundPayment | `/hotel/house_refund_payment` |
| addNewPayment | `/hotel/add_new_payment` |
| additionalPaymentMethodsCrm | `/hotel/get_additional_payment_methods_crm` |
| addNewPaymentMethod | `/hotel/add_new_payment_method` |
| deleteNewPaymentMethod | `/hotel/delete_new_payment_method` |
| changeStatusAdditionalPaymentMethod | `/hotel/change_status_additional_payment_method` |
| cancelScheduledPayment | `/hotel/cancel_scheduled_payment` |
| scheduledPayment | `/hotel/get_scheduled_payment` |
| scheduledPayments | `/connect/payment/getPendingPayments` |
| voidPayment | `/hotel/void_payment` |
| refundPayment | `/hotel/refund_payment` |
| addPaymentsOptions | `/hotel/add_payments_options` |
| deletePaymentsHotels | `/hotel/delete_payments_hotels` |
| paymentProcessingFailedPayment | `/hotel/payment_processing_failed_payment` |
| sendPaymentRequest | `/connect/payment/send_payment_request` |
| stripeTerminalPaymentConfirmation | `/payment/stripe/terminal` |
| adyenTerminalPaymentConfirmation | `/payment/Adyen/terminalPayment` |
| authorizeCreditCardPayment | `/hotel/authorize_credit_card` |
| generateOnboardingLink | `/connect/PaymentGateways/generateOnboardingLink` |
| createExternalAccount | `/connect/StripeOnboarding/createExternalAccount` |
| getGatewaySettings | `/connect/PaymentGateways/getSettings` |
| updateStatementDescriptor | `/connect/PaymentGateways/updateStatementDescriptor` |
| addPayByLinkPayment | `/connect/PayByLink/create` |
| sentPayByLinkTab | `/connect/PayByLink/findByType` |
| sentPayByLinkGetURL | `/connect/PayByLink/getUrl` |
| sentPayByLinkCancel | `/connect/PayByLink/cancel` |
| sentPayByLinkResend | `/connect/PayByLink/resend` |
| getInProgressPaymentsList | `/payment/PaymentTransactions/getInProgressList` |
| calculatePaymentFees | `payment/calculate_payment_fees` |
| getSmartPolicyCancellationPayments | `payment/getSmartPolicyCancellationPayments` |

### Other Service Classes

#### PaymentsConfigurationService.ts
| Property Name | Endpoint URL |
|--------------|-------------|
| getOnboardingStatus | `{PCS_BASE_URL}/onboarding/property/{propertyId}/processors/{paymentProcessor}/status` |
| getPaymentConfiguration | `{PCS_BASE_URL}/property?propertyId={propertyId}` |
| getCustomPaymentMethods | `{PCS_BASE_URL}/property/{propertyId}/payment-methods` |
| connectProcessor | `{PCS_BASE_URL}/property-processors` |
| updateCustomPaymentMethodState | `{PCS_BASE_URL}/property/{propertyId}/payment-methods/{methodId}` |

#### ReservationsService.ts
| Property Name | Endpoint URL |
|--------------|-------------|
| updateArrivalTime | `/connect/reservations/update_arrival_time` |
| sendEmailReservationFolio | `/connect/reservations/send_email_reservation_folio` |
| generateInvoice | `/connect/invoices/invoicing_reservation` |
| openInvoice | `/connect/invoices/open_invoice` |
| openCreditNote | `/connect/invoices/downloadReservationCreditNote` |
| changeStatusOne | `/connect/invoices/changeStatusOne` |
| printFolio | `/connect/reservations/get_print_reservation_folio` |
| sendEmailConfirmationReservations | `/hotel/send_email_confirmation_reservations` |
| deleteReservation | `/connect/reservations/delete_reservation` |
| restoreReservation | `/connect/reservations/restore_reservation` |
| setStatus | `/connect/reservations/set_reserva_status` |
| reservation | `/connect/reservations/get_reservation` |
| hasActiveReservations | `/hotel/has_active_reservations` |
| printConfirmationReservations | `/hotel/print_confirmation_reservations` |
| updateReservation | `/connect/reservations/update_reservation` |
| addReservation | `/connect/reservations/add_reservation` |
| reservations | `/connect/reservations/get_reservations` |
| importBulk | `/connect/reservations/import_bulk` |
| reservationFiles | `/connect/reservations/get_reservation_files` |
| reservationTotals | `/connect/reservations/get_reservation_totals` |
| reservationsInvoices | `/connect/reservations/get_reservations_invoices` |
| chosenReservations | `/connect/reservations/get_chosen_reservations` |
| actionOnChosenReservations | `/connect/reservations/action_on_chosen_reservations` |
| removeReservationDoc | `/hotel/remove_reservation_doc` |
| addReservationDocs | `/hotel/add_reservation_docs` |
| find | `/reservations/find` |
| reservationGovReceiptView | `/connect/reservations/reservationGovReceiptView` |
| reservationPII | `/connect/reservations/get_custom_pii_field` |
| getPrintReservations | `/connect/reservations/get_print_reservations` |
| unlinkable | `/group_profiles/reservations/unlinkable` |
| routedSummary | `/group_profiles/transactions/routed_summary` |
| calculateTotals | `/connect/reservations/calculateTotals` |
| calculateReservationTotals | `/connect/reservations/calculateReservationTotals` |
| bookingCancelTerms | `/connect/reservations/booking_cancel_terms` |
| reservationTerms | `/connect/channels/reservation_terms` |

#### RoomTypesService.ts
| Property Name | Endpoint URL |
|--------------|-------------|
| findOne | `/connect/roomtypes/find_one` |
| find | `/connect/roomtypes/find` |
| create | `/connect/roomtypes/create` |
| update | `/connect/roomtypes/update` |
| delete | `/connect/roomtypes/delete` |
| reorder | `/connect/roomtypes/reorder` |
| getDefaultRoomFeatures | `/connect/roomtypes/getDefaultRoomFeatures` |
| roomTypesCapacity | `/hotel/checkRoomTypesCapacity` |
| checkRoomTypes | `/hotel/check_roomTypes` |
| engagedRooms | `/hotel/get_engaged_rooms` |
| updateRoomsRelations | `/hotel/update_rooms_relations` |
| removeRoomTypes | `/hotel/update_room_type` |
| roomTypes | `/connect/roomtypes` |
| blocks | `/connect/roomtypes/blocks` |
| contactWithMarketingManager | `/hotel/contactWithMarketingManager` |

#### CreditCardService.ts
| Property Name | Endpoint URL |
|--------------|-------------|
| save | `/hotel/save_credit_card` |
| update | `/hotel/update_credit_card` |
| delete | `/hotel/delete_credit_card` |
| authorize | `/hotel/authorize_credit_card` |
| edit | `/hotel/edit_credit_card` |
| logs | `/hotel/get_credit_card_logs` |
| groupProfilesCreditCards | `/group_profiles/credit_cards/find` |
| list | `/connect/CreditCard/list` |
| add | `/connect/CreditCard/add` |
| findCreditCard | `/connect/CreditCard/findByReservation` |
| importCreditCard | `/connect/CreditCard/importToReservation` |
| downloadCreditCardFromMa | `/connect/CreditCard/downloadDataFromMa` |
| reportInvalidCreditCard | `/connect/CreditCard/invalidateCreditCard` |

#### HotelService.ts
| Property Name | Endpoint URL |
|--------------|-------------|
| hideOverdueNotice | `/hotel/hide_overdue_notice` |
| checkRoomAssignStatus | `/hotel/check_room_assign_status` |
| upUserGateway | `/connect/PaymentGateways/create` |
| deleteStockEmail | `/hotel/delete_stock_email` |
| saveStockEmails | `/hotel/save_stock_emails` |
| setRoomStatus | `/hotel/in_house_room` |
| previousGuests | `/hotel/get_previous_guests` |
| editCustomFields | `/hotel/edit_custom_fields` |
| freeRooms | `/hotel/get_free_rooms` |
| updateAccomodationsGuest | `/hotel/update_accomodations_guest` |
| saveRoomNumber | `/hotel/save_room_number` |
| updateAdditionalGuests | `/hotel/update_additional_guests` |
| setAssignedGuest | `/hotel/set_assigned_guest` |
| updateRates | `/connect/rates/update` |
| saveSharedInventory | `/connect/shared_inventory/save` |
| removeSharedInventory | `/connect/shared_inventory/remove` |
| content | `/hotel/get_content` |
| groupList | `/group_profiles/find` |
| groupItem | `/group_profiles/find_one` |
| groupItemSummary | `/group_profiles/summary/find_one` |
| createGroupItem | `/group_profiles/create` |
| updateGroupItem | `/group_profiles/update` |
| deleteGroupItem | `/group_profiles/delete` |
| anonymizeGroupItem | `/group_profiles/anonymize` |
| restoreGroupItem | `/group_profiles/restore` |
| duplicateGroupItem | `/group_profiles/duplicate` |

#### ReportsService.ts
| Property Name | Endpoint URL |
|--------------|-------------|
| email | `/connect/reports/email` |
| roomsReport | `/connect/reports/get_rooms_report` |
| channelProductionReport | `/connect/reports/get_channel_production_report` |
| commissionReport | `/hotel/get_commission_report` |
| dailyReport | `/connect/reports/get_daily_report` |
| houseAccountTransactions | `/connect/reports/house_account_transactions` |
| transactionsForRefundModal | `/connect/reports/transactions_for_refund_modal` |
| transactionsByReservation | `/connect/reports/transactions_by_reservation` |
| roomAssignmentsReport | `/connect/reports/get_room_assignments_report` |
| stockReport | `/connect/reports/stock_report` |
| payoutsReport | `/connect/PayoutReport/pastPayouts` |
| payoutsReportV2 | `/connect/PayoutReport/pastPayoutsV2` |
| futurePayoutsReport | `/connect/reports/future_payouts_report` |
| groupProfileTransactions | `/connect/reports/group_profile_transactions` |
| savePoliceReportConfig | `/connect/reports/save_police_report_config` |
| getPoliceReportConfig | `/connect/reports/getPoliceReportConfig` |
| updatePoliceReportConditions | `/connect/reports/police_report_update_conditions` |
| checkPolice | `/connect/reports/police_check` |
| paymentProcessingReport | `/connect/reports/get_scheduled_payments_report` |
| monthlyStatementReport | `/report/monthly_statement/summary` |
| italianPoliceReport | `/connect/ItalyPoliceReport/preview` |
| monthlyStatementRebuildReports | `/report/monthly_statement/generateMissingMonthlyStatements` |

#### GuestsService.ts
| Property Name | Endpoint URL |
|--------------|-------------|
| guestReservation | `/hotel/get_customer_reservation` |
| guestPII | `/hotel/get_customer_pii_field` |
| filters | `/connect/guests/filters` |
| find | `/connect/guests/find` |
| findDuplicates | `/connect/guests/findDuplicates` |
| liveSearch | `/connect/guests/liveSearch` |
| findOneBaseInfo | `/connect/guests/findOneBaseInfo` |
| setStatus | `/connect/guests/setStatus` |
| anonymize | `/connect/guests/anonymize` |
| findOne | `/connect/guests/findOne` |
| updateGuestDetails | `/connect/guests/updateOne` |
| disablePromoContent | `/connect/guests/disablePromoContent` |
| updatePhoto | `/connect/guests/updatePhoto` |
| guestHistory | `/connect/guests/findReservations` |
| findNotes | `/connect/guests/findNotes` |
| addNote | `/connect/guests/addNote` |
| updateNote | `/connect/guests/updateNote` |
| archiveNote | `/connect/guests/archiveNote` |
| restoreNote | `/connect/guests/restoreNote` |
| findDocuments | `/connect/guests/findDocuments` |
| uploadDocuments | `/connect/guests/uploadDocuments` |
| deleteDocument | `/connect/guests/deleteDocument` |
| updateGuestInfoFromReservation | `/connect/guestReservations/updateOne` |
| addGuestToReservation | `/connect/guestReservations/addOne` |
| removeGuestFromReservation | `/connect/guestReservations/deleteOne` |

#### Additional Service Files (selected highlights)

| Service File | Endpoint URLs |
|-------------|--------------|
| HouseAccountsService.ts | `/hotel/void_house_account_transaction`, `/hotel/add_house_account`, `/hotel/update_house_account`, `/hotel/set_house_account_status`, `/hotel/add_room_revenue`, `/hotel/delete_room_revenue_transaction` |
| CashDrawersService.ts | `/hotel/set_cash_drawer_status`, `/hotel/add_cash_drawer`, `/hotel/update_cash_drawer`, `/hotel/access_open_drawers_emails`, `/hotel/add_cash_transaction`, `/hotel/get_cash_drawers_for_close`, `/hotel/get_opened_cash_drawer_info`, `/hotel/get_closed_cash_drawer_info`, `/hotel/cashier_report_emails`, `/hotel/closed_cash_drawer_email`, `/hotel/get_cash_drawers_report`, `/hotel/get_grouped_cash_reports`, `/hotel/open_drawer`, `/hotel/get_cash_drawers`, `/hotel/close_drawer`, `/hotel/get_user_cash_drawers` |
| NotesService.ts | `/connect/notes/add_reservation_note`, `/connect/notes/restore_reservation_note`, `/connect/notes/update_reservation_note`, `/connect/notes/archive_reservation_note`, `/connect/reservations/get_reservation_notes`, `/group_profiles/notes/find`, `/group_profiles/notes/create`, `/group_profiles/notes/update`, `/group_profiles/notes/delete`, `/connect/reports/save_notes_report_config`, `/connect/reports/getNotesReportConfig`, `/connect/reports/notes_check` |
| AddonsService.ts | `/connect/addons/reorder`, `/connect/addons/set_status`, `/connect/addons/delete`, `/connect/addons/update`, `/connect/addons/create`, `/connect/addons/void`, `/connect/addons/find_available` |
| FoliosService.ts | `/connect/folios/set_default_configuration`, `/connect/folios/delete_config`, `/connect/folios/load_folio_configs`, `/connect/folios/save_config`, `/connect/folios/update_reservations_folio_configs`, `/connect/folios/getConfigs`, `/connect/folios/deleteFolio`, `/connect/folios/saveFolio`, `/connect/folios/changeReservationConfig`, `/connect/folios/reservation_summary`, `/connect/folios/find`, `/connect/folios/move_transactions_by_types`, `/connect/folios/route_transactions_by_types`, `/connect/folios/move_transactions`, `/connect/folios/route_transactions`, `/connect/folios/changeGroupProfileConfig`, `/group_profiles/print_folio` |
| InvoicesService.ts | `/connect/invoices/findInvoicesAndRecipients`, `/connect/invoices/emailInvoice`, `/connect/invoices/findNonInvoicedTransactions`, `/connect/invoices/createReservationInvoice`, `/connect/invoices/requestInvoiceCancel`, `/connect/invoices/getInvoiceDataForCreditNote`, `/connect/invoices/createReservationCreditNote`, `/connect/invoices/findInvoiceSetup`, `/connect/invoices/updateInvoiceSetup` |
| EmailsService.ts | `/connect/emails/get_email_template_info`, `/connect/emails/set_active_template`, `/connect/emails/delete_template`, `/hotel/send_test_email`, `/connect/emails/resent_from_log`, `/connect/emails/set_active_preference`, `/connect/emails/add_preference_recipients`, `/connect/emails/add_email_schedule`, `/connect/emails/get_email_schedule`, `/connect/emails/update_email_schedule`, `/connect/emails/set_active_schedule`, `/connect/emails/delete_schedule`, `/connect/emails/add_email_template`, `/connect/emails/revert_to_default`, `/connect/emails/update_email_template`, `/connect/emails/send_composed_email`, `/connect/emails/email_view`, `/connect/emails/cancel_scheduled_email`, `/group_profiles/email/send_folio` |
| UsersService.ts | `/associations/loader/hotelUsers`, `/my_organization/owners/createOne`, `/my_organization/owners/assignOne`, `/my_organization/owners/editOne`, `/my_organization/owners/searchUsersToAssignAsAdmin`, `/my_organization/owners/removeAdminFromOrganization`, `/my_organization/users/findOne`, `/my_organization/users/createOne`, `/my_organization/users/editOne`, `/my_organization/users/removeAllOrganizationPropertyAssignments`, `/users/findOne`, `/users/findUsersAutoLogoutSettings`, `/users/createOne`, `/users/editOne`, `/users/removeFromProperty`, `/hotel/getAllPropertyUsers`, `/my_organization/owners/find`, `/my_organization/owners/changeStatusOne`, `/my_organization/owners/reSendActivationEmailOne`, `/my_organization/owners/resetPassword`, `/my_organization/owners/resetMfa`, `/my_organization/owners/changeAuthType`, `/my_organization/users/find`, `/my_organization/users/changeStatusOne`, `/users/find` |
| IntegrationsService.ts | `/connect/integrations/get_client_details`, `/connect/integrations/set_app_settings`, `/connect/integrations/refresh_app_settings`, `/connect/integrations/update_app`, `/connect/integrations/send_integration_request`, `/connect/integrations/save_czech_sales_params`, `/connect/integrations/save_fact_connection_params`, `/connect/integrations/get_dev_account_apps`, `/connect/integrations/save_pilot_opt_in`, `/connect/integrations/get_available_clients`, `/connect/integrations/disconnect/sageOneBR`, `/connect/integrations/save_sageone`, `/connect/integrations/get_payment_gateway`, `/connect/integrations/validate_police_report_spain`, `/connect/integrations/save_police_report_spain`, `/connect/integrations/get_integration_pii_data`, `/connect/integrations/generate_eet_receipt`, `/connect/integrations/get_receipts`, `/connect/integrations/trustYou`, `/connect/integrations/getPropertyInvoiceIntegration`, `/connect/integrations/savePropertyInvoiceIntegration`, `/connect/integrations/generateInvoice`, `/connect/integrations/voidInvoice`, `/hotel/update_hardware_terminal`, `/hotel/update_hardware_terminal_status`, `/connect/integrations/sendIntegrationAccessRequest`, `/connect/integrations/checkIntegrationRequestStatus` |
| DistributionService.ts | `/hotel/get_ma_content`, `/hotel/delete_closeout`, `/hotel/save_closeout`, `/hotel/update_channel_status`, `/hotel/save_last_room_allotment`, `/hotel/save_property_allotment`, `/hotel/save_years_in_advance`, `/hotel/create_account` |
| AllotmentBlocksService.ts | `/allotment_blocks/create`, `/allotment_blocks/update`, `/allotment_blocks/updatable`, `/allotment_blocks/delete`, `/allotment_blocks/restore`, `/allotment_blocks/find_one`, `/allotment_blocks/matrix/find_one`, `/allotment_blocks/find`, `/allotment_blocks/find_linkable`, `/allotment_blocks/inventories/release_one`, `/allotment_blocks/documents/find`, `/allotment_blocks/documents/create`, `/allotment_blocks/documents/delete`, `/allotment_blocks/findAlreadyAssignedRoomsForInterval`, `/allotment_blocks/findAvailableRoomsForInterval` |
| SourcesService.ts | `/hotel/delete_primary_source`, `/hotel/change_source_status`, `/hotel/get_ota_sources`, `/hotel/change_third_source_status`, `/hotel/change_sub_source_status`, `/hotel/add_third_party_source`, `/hotel/edit_sub_source`, `/hotel/delete_sub_source`, `/hotel/add_primary_source`, `/hotel/edit_primary_source`, `/hotel/update_active_channel` |
| ProductsService.ts | `/hotel/set_products_order`, `/hotel/add_product`, `/hotel/update_product`, `/hotel/delete_product`, `/hotel/update_product_stock`, `/hotel/add_new_product`, `/hotel/delete_additional_product` |
| TerminalConfigurationService.ts | `/payment/stripe/getTerminalConnectionToken`, `/connect/terminal/TerminalList`, `/connect/terminal/registerTerminal`, `/connect/terminal/deleteTerminal`, `/payment/Adyen/terminalCardAcquisition`, `/payment/Adyen/terminalPayment`, `/payment/Adyen/terminalCancel` |
| RolesService.ts | `/my_organization/roles/find`, `/my_organization/roles/deleteOne`, `/my_organization/roles/changeStatusOne`, `/my_organization/roles/findOne`, `/my_organization/roles/createOne`, `/my_organization/roles/updateOne`, `/my_organization/roles/getPermissionsList`, `/roles/find`, `/roles/deleteOne`, `/roles/changeStatusOne`, `/roles/findOne`, `/roles/createOne`, `/roles/updateOne`, `/roles/getPermissionsList` |
| AvailabilityService.ts | `/connect/availability/set`, `/hotel/save_availability_overbooking`, `/connect/availability/get`, `/connect/availability/get_logs`, `/hotel/get_availability_list`, `/connect/price_differentials/get`, `/connect/price_differentials/save` |
| ContactsService.ts | `/group_profiles/contacts/find_one`, `/group_profiles/contacts/find`, `/group_profiles/contacts/create`, `/group_profiles/contacts/update`, `/group_profiles/contacts/delete`, `/group_profiles/contacts/anonymize`, `/group_profiles/contacts/restore` |
| GuestProfileService.ts | `/guest-profiles/v1/profiles/filters`, `/guest-profiles/v1/profiles/filters/statuses` |
| GroupInvoiceService.ts | `/connect/invoices/invoicing_group_profile`, `/group_profiles/documents/get_invoices`, `/connect/invoices/open_invoice` |
| MybookingsService.ts | `/booking_engine/settings/find`, `/booking_engine/settings/update`, `/booking_engine/whitelisteddomains/add`, `/booking_engine/whitelisteddomains/delete`, `/booking_engine/whitelisteddomains/list` |
| SecurityService.ts | `/connect/security/add_users_auto_logout`, `/connect/security/change_property_ownership` |
| UserSettingsService.ts | `/hotel/save_user_settings`, `/hotel/set_user_language`, `/identity/changePassword`, `/identity/resetMfa` |
| ProductCategoriesService.ts | `/hotel/add_product_category`, `/hotel/update_product_category`, `/hotel/delete_product_category` |
| AmplifyService.ts | `/amplify/getCloudbedsUniversityLink`, `/amplify/getRevenueReservationsChartData` |
| ExperienceService.ts | `/smartpolicies/policyText/getHumanReadableText` |
| PasswordsService.ts | `/hotel/get_credit_card_logs` |
| DemoService.ts | `/hotel/hide_trial_bar`, `/hotel/convertDemoToLive`, `/hotel/getDemoConvertPrices` |
| ActivityLogService.ts | `/connect/integrations/activity_log`, `/hotel/get_activity_list` |
| PackagesService.ts | `/connect/packages/save`, `/connect/packages/delete`, `/connect/packages/set_active`, `/connect/packages/reset_addons_settings`, `/connect/packages/debug` |
| GuestportalService.ts | `/connect/guestPortalSetting/find`, `/connect/guestPortalSetting/update` |
| HouseKeepingService.ts | `/housekeeping/getHouseKeepingConditions` |
| PropertiesSwitcherService.ts | `/connect/common/getPropertySwitcherInfo` |
| PropertiesService.ts | `/my_organization/properties/find` |
| MyallocatorService.ts | `/hotel/email_link_ma_account`, `/hotel/link_ma_account`, `/hotel/get_ma_link_account_data` |
| OauthService.ts | `/connect/tos_agreement/accept`, `/connect/tos_agreement/is_accepted`, `/connect/integrations/regenerate_client_secret` |
| NotificationService.ts | `/connect/notifications/unsubscribe` |
| PieService.ts | `/hotel/get_activity_pie_list` |
| DashboardWidgetsService.ts | `/connect/dashboard/section`, `/hotel/print_confirmation_reservations`, `/connect/dashboard/get_reservation_booking_rooms`, `/connect/dashboard` |
| DashboardOtaService.ts | `/connect/dashboard/ota`, `/connect/dashboard/outlook_ota`, `/connect/dashboard/top_ten_locations` |
| AnalyticsService.ts | `/hotel/update_hotel_ga` |
| GuestMisconductReportService.ts | `/myallocator/reportGuestMisconduct` |
| AmenityService.ts | `/hotel/amenities`, `/hotel/amenities/all` |
| GuestStatusService.ts | `/hotel/save_guests_status` |
| FactIntegrationService.ts | `/connect/fact/getTaxes`, `/connect/fact/issueInvoice`, `/connect/fact/issueCreditNote` |
| TaxesAndFeesService.ts | `/connect/taxes_and_fees/deactivate`, `/hotel/add_new_fee_or_tax`, `/connect/ManualTaxFee/calculateTotal`, `/hotel/void_fee_or_tax_transaction` |
| AdjustmentsService.ts | `/hotel/add_new_adjust`, `/hotel/void_adjustment` |
| CacheService.ts | `/connect/common/cache_update`, `/hotel/sync_cache` |
| RegistrationCardsService.ts | `/hotel/regCard` |
| SystemTimezonesService.ts | `/hotel/timezone_menu` |
| SetupGuidesService.ts | `/hotel/lets_get_started` |
| InventoryCacheService.ts | `/connect/inventory_cache/get` |
| GuestProfileApi.ts (swagger) | `/guest-profiles/v1` (full CRUD) |
| HotelProfileService.ts | `/connect/geocoder/getCoordinates` |
| OptInSettingsService.ts | `/connect/opt_in/get`, `/connect/opt_in/save` |
| BookingsService.ts | `/hotel/bookingSettings`, `/connect/customBooking/find`, `/connect/customBooking/update` |
| ReservationStepsService.ts | `/hotel/get_available_rooms`, `/hotel/get_available_rooms_for_edit`, `/group_profiles/names/find`, `/group_profiles/names/find_one` |
| GroupDocumentsService.ts | `/group_profiles/documents/upload_documents` |

---

## 2.3 Per-MFE Direct API Calls

Which MFE repos make direct API calls and to which routes.

### mfd-payments

Source: `repos/mfd-payments/src/`

| File | API Routes Called |
|------|-----------------|
| `config/constants/common/urls.ts` | Defines `PCS_BASE_URL` = `{API_BASE_ISLAND_URL}/payments-configuration/v1.0` |
| `features/payment-portal/disputes/urls.ts` | Defines `DISPUTES_BASE_URL` = `{API_BASE_ISLAND_URL}/disputes/v1/disputes` |
| `features/payment-portal/reports/.../useGetICFees.ts` | `/connect/PaymentReports/ms_interchange` |
| `features/payment-options/cbp-setup/.../useMutationSubmitOnboarding.ts` | `{PCS_BASE_URL}/property/onboard` |
| `features/payment-options/cbp-setup/.../useGetProcessorBanks.ts` | `{PCS_BASE_URL}/onboarding/processors` |
| `features/payment-options/cbp-setup/.../useGetPaymentProcessorMissingData.ts` | `{PCS_BASE_URL}/onboarding/property/{PROPERTY_ID}/processors/{paymentProcessor}/status` |
| `features/payment-options/cbp-setup/.../useMutationSubmitMissingOnboardingData.ts` | `{PCS_BASE_URL}/onboarding/property/{PROPERTY_ID}/processors/{paymentProcessor}/additional-data` |
| `features/vcc-import/hooks/useSaveCreditCard.ts` | `/hotel/save_credit_card` |
| `hooks/api/payment-portal/useQueryPostCreateStripeAccountSession.ts` | `{PCS_BASE_URL}/property/{PROPERTY_ID}/stripe-session` |
| `services/api/payment-portal/mutations/useMutationCounterDispute.ts` | `{DISPUTES_BASE_URL}/{disputeId}/evidence` |
| `services/api/payment-portal/mutations/useMutationAcceptDispute.ts` | `{DISPUTES_BASE_URL}/{disputeId}/accept` |
| `services/api/payment-portal/queries/useQueryDisputesApi.ts` | `{DISPUTES_BASE_URL}/search` |
| `services/api/payment-portal/queries/useQueryDisputeStatistics.ts` | `{DISPUTES_BASE_URL}/statistics` |
| `services/api/payment-portal/queries/useQueryInstantPayoutBannerConfiguration.ts` | `{PCS_BASE_URL}/property/{PROPERTY_ID}/stripe-banner-configuration` |
| `services/api/payment-options/mutations/useMutationCreateCustomPaymentMethod.ts` | `{PCS_BASE_URL}/property/{PROPERTY_ID}/payment-methods` |
| `services/api/payment-options/mutations/useMutationUpdateProcessorState.ts` | `{PCS_BASE_URL}/property-processors/{PROPERTY_ID}/{args}` |
| `services/api/payment-options/mutations/useMutationUpdateChannelProcessingSettings.ts` | `{PCS_BASE_URL}/property/{PROPERTY_ID}/channel-instructions` |
| `services/api/payment-options/mutations/useMutationDeleteCustomPaymentMethod.ts` | `{PCS_BASE_URL}/property/{PROPERTY_ID}/payment-methods` |
| `services/api/payment-options/mutations/useMutationExchangeStripeOAuth.ts` | `{PCS_BASE_URL}/connect/stripe/oauth/callback` |
| `services/api/payment-options/mutations/useMutationUpdateCustomPaymentMethodState.ts` | `{PCS_BASE_URL}/property/{PROPERTY_ID}/payment-methods/{methodId}` |
| `services/api/payment-options/mutations/useMutationUpdateCvvSettings.ts` | `{PCS_BASE_URL}/property/{PROPERTY_ID}/credit-card-settings` |
| `services/api/payment-options/mutations/useMutationUpdateAuthorizationSettings.ts` | `{PCS_BASE_URL}/property/{PROPERTY_ID}/authorization-settings` |
| `services/api/payment-options/mutations/useMutationConnectProcessor.ts` | `{PCS_BASE_URL}/property-processors` |
| `services/api/payment-options/queries/useQueryCustomPaymentMethods.ts` | `{PCS_BASE_URL}/property/{PROPERTY_ID}/payment-methods` |
| `services/api/payment-options/mutations/useMutationGenerateStripeOAuth.ts` | `{PCS_BASE_URL}/connect/PaymentGateways/generateOnboardingLink` |
| `services/api/payment-options/queries/useQueryPropertyPaymentConfiguration.ts` | `{PCS_BASE_URL}/property?propertyId={PROPERTY_ID}` |
| `services/api/payment-options/queries/useQueryPropertyAvailableProcessorsConfiguration.ts` | `{PCS_BASE_URL}/property-processors?{queryParams}` |

### mfd-folio

Source: `repos/mfd-folio/src/`

| File | API Routes Called |
|------|-----------------|
| `models/authorizations/useMutationVoidAuthorization.ts` | `/connect/payment/add` (mutationKey) |
| `models/authorizations/useMutationCaptureAuthorization.ts` | `/connect/payment/add` (mutationKey) |

Note: mfd-folio mostly consumes mfd-common React Query hooks rather than defining its own endpoints.

### mfd-manage

Source: `repos/mfd-manage/src/`

| File | API Routes Called |
|------|-----------------|
| `features/Policies/hooks/useGetSmartPolicyMaxAuthorizationRange.ts` | `/connect/payment/getSmartPolicyMaxAuthorizationRange` |
| `features/InvoicesAndDocuments/components/PdfPreviewButton.tsx` | `/connect/invoices/downloadDummyReservationInvoicePreview` |

### mfd-heads-and-beds

Source: `repos/mfd-heads-and-beds/src/`

| File | API Routes Called |
|------|-----------------|
| `features/ReservationExportWizard/services/exportService.ts` | `/hotel/reservations_export_xls` |
| `features/GuestProfileDrawer/.../constants.ts` | `/guest-profiles/v1/profiles` |
| `features/ReservationDetailsDrawer/.../useRoomLockMutations.ts` | `/connect/calendar/room_lock`, `/connect/calendar/room_unlock` |
| `features/ReservationDetailsDrawer/.../constants.ts` | `/connect/file/downloadPropertyFile`, `/connect/invoices/open_invoice`, `/connect/invoices/downloadReservationCreditNote` |

### mfd-calendar

Source: `repos/mfd-calendar/src/`

| File | API Routes Called |
|------|-----------------|
| `features/Panels/DetailsPanel/GroupProfileDetails/.../useQueryGroupProfileSummary.ts` | `/group_profiles/summary/find_one` |
| `features/Panels/DetailsPanel/RoomBlockForm/utils/refetchAndUpdateRoomEvents.ts` | `/connect/calendar/events` |
| `features/Panels/DetailsPanel/RoomBlockForm/.../useAvailableRooms.ts` | `/api/v1.1/getAvailableRoomTypes` |
| `features/Panels/SidePanel/Assignments/constants/assignments.ts` | `/connect/calendar/unassigned_reservations`, `/connect/calendar/assign_room`, `/connect/calendar/auto_assign` |
| `models/reservations/.../useQueryGroupReservations.ts` | `/reservations/find` |
| `libs/api/reactQuery/hooks/roomBlock/useUpdateRoomBlock.ts` | `/api/v1.3/putRoomBlock` |
| `libs/api/reactQuery/hooks/roomBlock/useDeleteRoomBlock.ts` | `/api/v1.3/deleteRoomBlock` |
| `libs/api/reactQuery/hooks/roomBlock/useCreateRoomBlock.ts` | `/api/v1.3/postRoomBlock` |
| `libs/api/reactQuery/hooks/roomBlock/useQueryRoomBlock.ts` | `/api/v1.1/getRoomBlocks` |
| `utilities/virtualization/chunkLoader.ts` | `/connect/calendar/events` |
| `services/autoAssignReservations.ts` | `/connect/calendar/auto_assign_reservations` |
| `services/useQueryRoomRelations.ts` | `/connect/calendar/room_relations` |
| `services/useAutoAssignMutation.ts` | `/connect/calendar/auto_assign_reservations` |
| `services/RoomLockService.ts` | `/connect/calendar/room_lock`, `/connect/calendar/room_unlock` |
| `services/fetchAllotmentBlocksForRange.ts` | `/connect/calendar/groups` |

### mfd-group-housing

Source: `repos/mfd-group-housing/src/`

| File | API Routes Called |
|------|-----------------|
| `features/AllotmentBlocks/.../AllotmentBlockTabs.tsx` | `/connect/availability/get` |
| `models/groupProfiles/.../useQueryExportGroupProfiles.ts` | `/group_profiles/group_profiles/export` |
| `models/groupProfiles/.../useMutationUnlinkEventFromProfile.tsx` | `/group_profiles/unlink_from_profile` |
| `models/groupProfiles/.../useMutationLinkEventToProfile.tsx` | `/group_profiles/link_to_profile` |
| `models/groupDocuments/useQueryGroupDocuments.ts` | `/group_profiles/documents/get_invoices` |
| `models/groupDocuments/useMutationUploadGroupDocuments.ts` | `/group_profiles/documents/upload_documents` |
| `models/groupDocuments/useMutationDeleteGroupDocument.ts` | `/group_profiles/documents/delete_document` |
| `models/availability/.../useQueryAvailability.ts` | `/connect/availability/get` |

### mfd-accounting, mfd-guest-experience, mfd-insights, mfd-amplify, mfd-housekeeping

These MFEs had **zero direct API route string references** in their `src/` directories. They consume API data exclusively through mfd-common React Query hooks and mfd-core service re-exports.

### mfd-integrations

| File | API Routes Called |
|------|-----------------|
| `pages/MarketplaceAppSettings/constants.ts` | `/connect/img/integration/app_icon_generic.png` (static asset, not API) |

No direct API route calls — uses mfd-common hooks.
---

# 3. Backend → Backend REST Calls

## 3.1 MFD → External Service Calls

> Source: static analysis of `repos/mfd/`

| Source File | Target Service | Method / URL Pattern | Protocol |
|---|---|---|---|
| `classes/External/DataInsights/Services/DataInsightsClient.php` | DataInsights Service | `POST datainsights/v1.1/reports/query/data` | Guzzle HTTP |
| `classes/Interop/BillingPortal/ImmersiveExperienceClient.php` | Billing Portal | `POST https://{DOMAIN_BP}/...` | Symfony HttpClient |
| `classes/Slack/Transport/HttpSlackClient.php` | Slack API | Slack webhook/API | HTTP |
| `classes/Common/PaymentGateways/Adapters/Tokenex/TokenexAdapter.php` | Tokenex | Tokenization API | cURL |
| `classes/Common/PaymentGateways/Adapters/PayuLatamViaOS/PayuLatamViaOSAdapter.php` | PayU Latam | Payment processing API | cURL |
| `application/libraries/PortalSDK.php` | Portal SDK API | Various endpoints | cURL |
| `application/libraries/Localization.php` | OpenExchangeRates | `GET http://openexchangerates.org/api/...` | cURL |
| `application/libraries/Trident_gateway.php` | Trident Gateway | Payment gateway | cURL |
| `application/libraries/Api/PagerDuty/PagerDuty.php` | PagerDuty | PagerDuty API | cURL |
| `application/libraries/MFD/Integration/Fact.php` | Fact Integration | External integration API | cURL |
| `application/libraries/MFD/PaymentGateway/PaymentsOS/Client.php` | PaymentsOS | Payment gateway | cURL |
| `application/libraries/MFD/PaymentGatewayAuthenticator.php` | Moneris / PayPal / others | Gateway auth flows | cURL |
| `application/libraries/gateway/service/Gateway_service_paymentsos.php` | PaymentsOS | Payment gateway | cURL |
| `application/libraries/nmi/lib/nmi.class.php` | NMI Gateway | Payment processing | cURL |
| `application/models/Tokenex_model.php` | Tokenex | Tokenization | cURL |
| `application/controllers/Booking.php` | PayPal | PayPal IPN/checkout | cURL |
| `application/controllers/payment_gateway/Gateway_webhook.php` | External webhook verification | Various | cURL |
| `symfony-flex/src/Domain/Distribution/MyallocatorProxy/Service/MyallocatorProxyService.php` | MyAllocator | Distribution channel manager | Symfony HttpClient |
| `symfony-flex/src/Domain/Distribution/MyallocatorApi/Service/MyallocatorApiClient.php` | MyAllocator API | Distribution API | Symfony HttpClient |
| `symfony-flex/src/Domain/IntegrationEvent/Service/IntegrationEventService.php` | Integration Event endpoint | Event dispatch | Symfony HttpClient |

## 3.2 External Service → MFD Calls

### accounting-service → MFD (REST)

> Source: `repos/accounting-service/src/main/java/com/cloudbeds/accounting/integrations/mfd/rest/`
>
> Base URL: `${MFD_BASE_URL:https://api.cloudbeds-stage.com}` (set in `MfdSdkProperties`)

| Caller Class | MFD Endpoint | HTTP Method | Purpose |
|---|---|---|---|
| `PrivateApiMfdService` | `api/accounting/balanceTransfer` | POST | Sync balance transfer transaction back to MFD |
| `PrivateApiMfdService` | `api/accounting/folioConfigurationSave` | POST | Sync folio configuration save |
| `PrivateApiMfdService` | `api/accounting/folioConfigurationDelete` | POST | Sync folio configuration delete |
| `PrivateApiMfdService` | `api/accounting/folioConfigurationSetDefault` | POST | Sync set-default folio configuration |
| `PrivateApiMfdService` | `api/accounting/transactionRoute` | POST | Sync transaction routing |
| `PrivateApiMfdService` | `api/accounting/folioCreate` | POST | Sync folio creation |
| `PrivateApiMfdService` | `api/accounting/folioUpdate` | POST | Sync folio update |
| `PrivateApiMfdService` | `api/accounting/folioDelete` | POST | Sync folio deletion |
| `PrivateApiMfdService` | `api/accounting/syncFolioConfigToSource` | POST | Sync folio config to source |
| `PrivateApiMfdService` | `api/accounting/syncAutoroutingRule` | POST | Sync autorouting rule |
| `MyFrontDeskDataService` | `api/v1.1/getItems` | GET | Pull items and services from MFD |
| `MyFrontDeskDataService` | `api/v1.1/getTaxesAndFees` | GET | Pull taxes and fees from MFD |
| `MyFrontDeskDataService` | `api/v1.1/getPaymentMethods` | GET | Pull payment methods from MFD |

### accounting-service → MFD (gRPC)

> Config: `grpc-services.mfd-grpc.host: mfd-grpc.us2.cloudbeds-stage.com:443`

| Caller Class | MFD gRPC Service | Purpose |
|---|---|---|
| `TaxFeeServiceClient` | `mfd-grpc` (MFD's gRPC server) | Fetch tax/fee data |
| `BookingServiceClient` | `mfd-grpc` (booking service) | Fetch booking data |

### payments-configuration-service → MFD (REST)

| Caller Class | MFD Endpoint | Purpose |
|---|---|---|
| `MfdClientService` (shared library) | `api/v1.2/*` | MFD SDK calls (base URL: `${MFD_BASE_URL}/api/v1.2`) |

## 3.3 Service-to-Service Calls

### accounting-service → Other Services (gRPC)

> Source: `repos/accounting-service/src/main/java/com/cloudbeds/accounting/integrations/`

| Target Service | Client Class | Host Config | Purpose |
|---|---|---|---|
| **payments-processing-service** | `PaymentServiceClient` | `payments-processing-service.us1.cloudbeds-stage.com:443` | `GetPayment`, `GetPayments`, `GetPaymentsActions` |
| **payments-configuration-service** | `PaymentConfigurationServiceClient` | `payments-configuration-service.us1.cloudbeds-stage.com:443` | Payment gateway config lookups |
| **payment-methods-service** | `PaymentMethodsServiceClient` | (via gRPC factory) | Payment method details |
| **organization-service** | `PropertyServiceClient` | `organization-service.cloudbeds-stage.com:443` | Property profile, organization data |
| **user-service** | `UserServiceClient` | `user-service.cloudbeds-stage.com:443` | User details for transaction enrichment |
| **resource-service** | `ResourceServiceClient` | `resource-service.us2.cloudbeds-stage.com:443` | Resource lookups |
| **activity-log-service** | (via gRPC) | `activity-log.activity-log.svc.cluster.local:9090` | Activity log entries |
| **fiscal-document-service** | `PaymentAllocationsServiceClient`, `FiscalDocumentLockClient` | `fiscal-document.us2.cloudbeds-stage.com:443` | Payment allocations, fiscal doc locks |
| **distributed-id-service** | (via factory) | `distributed-id-service.cloudbeds-stage.com:443` | Unique ID generation |
| **mfd-grpc** | `TaxFeeServiceClient`, `BookingServiceClient` | `mfd-grpc.us2.cloudbeds-stage.com:443` | Tax/fee data, booking data |

### payments-processing-service → Other Services (gRPC)

| Target Service | Client Class | Host Config | Purpose |
|---|---|---|---|
| **payments-configuration-service** | `PaymentMethodsServiceGrpcClientFactory` | `application.grpc-services.payments-configuration.host` | Fetch payment methods via `PaymentMethodsServiceGrpc` and `PaymentMethodsServiceGrpc` (v2 + v1) |

### payments-configuration-service → Other Services

| Target Service | Client Class | Protocol | Purpose |
|---|---|---|---|
| **organization-service** | `OrganizationService` (via `PropertyServiceGrpc.PropertyServiceBlockingV2Stub`) | gRPC | `getPropertyProfile`, `getProperty` |
| **activity-log-service** | `ActivityLogGrpcClient` (via `ActivityLogServiceGrpc.ActivityLogServiceBlockingStub`) | gRPC | Write activity log entries |
| **distributed-id-service** | DI lib | gRPC | Unique ID generation |
| **Stripe API** | `StripeConnectApiClient`, `StripePlatformApiClient` | REST (Stripe SDK) | Stripe Connect/Platform operations |
| **PayU API** | `PayUApiClient` | REST (RestTemplate) | PayU processor management |
| **PayPal API** | `PayPalApiClient` | REST (OkHttp) | PayPal auth/linking |
| **dLocal API** | `DLocalApiClient` | REST (RestTemplate) | dLocal account/KYC management |
| **NMI API** | `NmiApiClient` | REST (RestTemplate) | NMI gateway validation |
| **PaySafe API** | `PaySafeApiClient` | REST (RestTemplate) | PaySafe validation |
| **MFD** | `MfdClientService` | REST | MFD SDK calls (`api/v1.2`) |

---

# 4. gRPC Route Map

## 4.1 gRPC Service Definitions

### payments-processing-service (Server)

**Implementation:** `repos/payments-processing-service/src/main/java/com/cloudbeds/payment/server/grpc/v1/PaymentGrpcService.java`

| gRPC Method | Proto Package | Deadline | Description |
|---|---|---|---|
| `GetPayment` | `cloudbeds.payment.v1.PaymentService` | 1000ms | Single payment lookup by property + payment/refund/capture ID |
| `GetPayments` | `cloudbeds.payment.v1.PaymentService` | 2000ms | Batch payment lookup by property + list of IDs |
| `GetPaymentsActions` | `cloudbeds.payment.v1.PaymentService` | 1000ms | Available actions (refund, void, cancel) for a set of payments |

### accounting-service (Server)

**gRPC services exposed (called by MFD):**

| gRPC Service | Implementation File | Called By |
|---|---|---|
| `PendingTransactionService` | `PendingTransactionGrpcService.java` | MFD (via `PendingTransactionServiceClient`) |
| `PostedTransactionService` | `PostedTransactionGrpcService.java` | MFD (via `PostedTransactionServiceClient`) |
| `TransactionService` | `TransactionGrpcService.java` | MFD |
| `MfdPublicApiTransactionService` | `MfdPublicApiTransactionService.java` | MFD (via `MfdPublicApiTransactionServiceClient`) |
| `TransactionToMfdTransactionService` | `TransactionToMfdTransactionGrpcService.java` | MFD (via `TransactionToMfdTransactionServiceClient`) |
| `DepositTransactionService` | (inferred from MFD client config) | MFD (via `DepositTransactionServiceClient`) |
| `InternalCodeService` | (inferred from MFD client config) | MFD (via `InternalCodeServiceClient`) |
| `AccountsReceivableLedgerService` | (inferred from MFD client config) | MFD (via `AccountsReceivableLedgerServiceClient`) |
| `SourceBalanceService` | (inferred from MFD client config) | MFD (via `SourceBalanceServiceClient`) |
| `SettingsService` | (inferred from MFD client config) | MFD (via `SettingsServiceClient`) |
| `FolioService` | (inferred from MFD client config) | MFD (via `FolioServiceClient`) |

### payments-configuration-service (Server)

| gRPC Service | Implementation File | Called By |
|---|---|---|
| `PropertyConfigurationService` | `PropertyConfigurationServiceImpl.java` | MFD (via `PropertyConfigurationServiceClient`) |
| `PaymentMethodsService` | `PaymentMethodsServiceImpl.java` | MFD (via `PcsPaymentMethodsServiceClient`), payments-processing-service |

### Proto Files Found

| File | Description |
|---|---|
| `repos/mfd/lib/private-network-gateway-connector/src/resources/png_service.proto` | Private Network Gateway proto |

## 4.2 gRPC Callers

### Callers of payments-processing-service

| Caller Service | Caller File | gRPC Method | Purpose |
|---|---|---|---|
| accounting-service | `integrations/paymentservice/grpc/clients/PaymentServiceClient.java` | `GetPayment` | Enrich transactions with payment details (5 call sites) |
| accounting-service | `integrations/paymentservice/grpc/clients/PaymentServiceClient.java` | `GetPayments` | Batch-enrich transaction lists (2 call sites) |
| accounting-service | `integrations/paymentservice/grpc/services/PaymentActionsService.java` | `GetPaymentsActions` | Folio UI refund/void button visibility |
| fiscal-document-service | (stub wired) | `GetPayment` | Fiscal document payment details |
| MFD (PHP) | `vendor/cloudbeds/protos-php` (installed but **unused**) | N/A | PHP proto client exists but is not called |

## 4.3 MFD gRPC Client Registry

> Source: `repos/mfd/application/config/grpc_clients.php`
>
> All clients are proxied through typed interfaces in `repos/mfd/classes/Grpc/Client/Proxy/Implementation/`

| Target Service | Proto Client Class | Default Host | gRPC Proxy Interface |
|---|---|---|---|
| **accounting-service** (Pending Transactions) | `PendingTransactionServiceClient` | `MFD_ACCOUNTING_SERVICE_GRPC_HOST` / PNG :4902 | `PendingTransactionServiceGrpcProxyInterface` |
| **accounting-service** (Posted Transactions) | `PostedTransactionServiceClient` | same as above | `PostedTransactionServiceGrpcProxyInterface` |
| **accounting-service** (MFD Public API Transactions) | `MfdPublicApiTransactionServiceClient` | same as above | `MfdPublicApiTransactionServiceGrpcProxyInterface` |
| **accounting-service** (Deposit Transactions) | `DepositTransactionServiceClient` | same as above | `DepositTransactionServiceGrpcProxyInterface` |
| **accounting-service** (Internal Codes) | `InternalCodeServiceClient` | same as above | `InternalCodeServiceGrpcProxyInterface` |
| **accounting-service** (Transaction-to-MFD) | `TransactionToMfdTransactionServiceClient` | same as above | `TransactionToMfdTransactionServiceGrpcProxyInterface` |
| **accounting-service** (AR Ledger) | `AccountsReceivableLedgerServiceClient` | same as above | `AccountsReceivableLedgerServiceGrpcProxyInterface` |
| **accounting-service** (Source Balance) | `SourceBalanceServiceClient` | same as above | `SourceBalanceGrpcProxyInterface` |
| **accounting-service** (Settings) | `SettingsServiceClient` | same as above | `SettingsServiceGrpcProxyInterface` |
| **accounting-service** (Folio) | `FolioServiceClient` | same as above | `FolioServiceGrpcProxyInterface` |
| **payments-configuration-service** (Payment Methods) | `PcsPaymentMethodsServiceClient` | `payments-configuration-service:8893` | `PaymentMethodsServiceGrpcProxyInterface` (Payment/PaymentConfiguration) |
| **payments-configuration-service** (Property Config) | `PropertyConfigurationServiceClient` | `payments-configuration-service:8893` | `PaymentConfigurationServiceGrpcProxyInterface` |
| **payments-configuration-service** (Terminal Config) | `TerminalConfigurationServiceClient` | `payments-configuration-service:8893` | `TerminalConfigurationServiceGrpcProxyInterface` |
| **payment-methods-service** (Methods V3) | `PaymentMethodsServiceClient` | `payment-methods-service:8093` | `PaymentMethodsGrpcProxyInterface` |
| **payment-methods-service** (Method Hash) | `PaymentMethodHashServiceClient` | `payment-methods-service:8093` | `PaymentMethodHashServiceGrpcProxyInterface` |
| **payment-sdk-api** (Element API Keys) | `ElementApiKeyServiceClient` | `payment-sdk-api:8093` | `PaymentSdkApiAuthServiceGrpcProxyInterface` |
| **organization-service** (Organization) | `OrganizationServiceClient` | `organization-service.cloudbeds-stage.com:443` | `OrganizationServiceGrpcProxyInterface` |
| **organization-service** (Property) | `PropertyServiceClient` | same as above | `PropertyServiceGrpcProxyInterface` |
| **organization-service** (Property Profile) | `PropertyProfileServiceClient` | same as above | `PropertyProfileServiceGrpcProxyInterface` |
| **occupancy-service** | `OccupancyServiceClient` | `occupancy-service.cloudbeds-stage.com:443` | `OccupancyServiceGrpcProxyInterface` |
| **user-service** | `UserServiceClient` | `user-service.cloudbeds-stage.com:443` | N/A (registered, usage TBD) |
| **guest-service** | `GuestServiceClient` | `guest-service.cloudbeds-stage.com:443` | `GuestServiceGrpcProxyInterface` |
| **group-profile-service** | `GroupProfileServiceClient` | `group-profile-service.us2.cloudbeds-stage.com:443` | `GroupProfileServiceGrpcProxyInterface` |
| **authentication-service** (JWT) | `JwtServiceClient` | `authentication-service.cloudbeds-stage.com:443` | `JwtServiceGrpcProxyInterface` |
| **authentication-service** (API Key) | `ApiKeyServiceClient` | same as above | `ApiKeyServiceGrpcProxyInterface` |
| **authentication-service** (Admin) | `AdminServiceClient` | same as above | `AdminServiceGrpcProxyInterface` |
| **authentication-service** (API Session) | `ApiSessionServiceClient` | same as above | `ApiSessionServiceGrpcProxyInterface` |
| **authentication-service** (SigninCode) | `SigninCodeServiceClient` | same as above | `SigninCodeServiceGrpcProxyInterface` |
| **permission-service** (Role Resources) | `RoleResourcesServiceClient` | `MFD_PERMISSION_SERVICE_GRPC_HOST` | `RoleResourcesServiceGrpcProxyInterface` |
| **permission-service** (Role Assignment) | `RoleAssignmentServiceClient` | same as above | `RoleAssignmentServiceGrpcProxyInterface` |
| **policy-service** (Evaluation) | `EvaluationServiceClient` | `MFD_POLICY_SERVICE_GRPC_HOST` | `EvaluationProxyInterface` |
| **smart-policy-service** (Groups) | `GroupServiceClient` | `MFD_SMART_POLICY_SERVICE_GRPC_HOST` | `GroupProxyInterface` |
| **smart-policy-service** (Group Types) | `GroupTypeServiceClient` | same as above | `GroupTypeProxyInterface` |
| **smart-policy-service** (Schedule Actions) | `ScheduleActionServiceClient` | same as above | `ScheduleProxyInterface` |
| **activity-log-service** | `ActivityLogServiceClient` | `MFD_ACTIVITY_LOG_GRPC_HOST` | `ActivityLogServiceGrpcProxyInterface` |
| **guest-portal-service** | `GuestPortalServiceClient` | `GUEST_PORTAL_SERVICE_GRPC_HOST` | `GuestPortalServiceGrpcProxyInterface` |
| **maapi-server** | `MAAPIServiceClient` | `maapi-server.cloudbeds-stage.com:443` | `MaapiServiceGrpcProxyInterface` |
| **country-requirements-service** | `CountryRequirementsServiceClient` | `GUEST_REQUIREMENTS_SERVICE_GRPC_HOST` | `CountryRequirementsServiceGrpcProxyInterface` |
| **external-offers-service** | `ExternalOffersServiceClient` | `EXTERNAL_OFFERS_SERVICE_GRPC_HOST` | `ExternalOffersServiceGrpcProxyInterface` |
| **resource-service** (V1 + V3) | `ResourceServiceClient`, `ResourceServiceV3Client` | `RESOURCE_SERVICE_GRPC_HOST` | `ResourceServiceGrpcProxyInterface`, `ResourceServiceV3GrpcProxyInterface` |
| **fiscal-document-service** | `FiscalDocumentServiceClient`, `FiscalDocumentConfigServiceClient` | `MFD_FISCAL_DOCUMENT_SERVICE_GRPC_HOST` / PNG :4902 | `FiscalDocumentServiceGrpcProxyInterface` |
| **marketplace-service** (6 clients) | `PropertyFeatureServiceClient`, `IntegrationStateServiceClient`, `ApplicationServiceClient`, `PartnerServiceClient`, `PropertyConfigurationServiceClient` (Marketplace), `UserAccessServiceClient`, `ClientTypeServiceClient` | `marketplace-service.marketplace.svc.cluster.local:9090` | N/A |
| **distributed-id-service** | `DistributedIdServiceClient` | `distributed-id-service:19090` | (via `DistributedIDClientWrapper`) |
| **private-network-gateway** | `PNGServiceClient` | `private-network-gateway.private-network-gateway.svc:4902` | N/A |

---

# 5. Kafka Event Topics

## 5.1 CDC Topics

> Source: MFD MySQL DB (`acessa` schema) → Debezium/CDC → Kafka → downstream consumers

| Topic Pattern | Source Table | Consumer Service(s) |
|---|---|---|
| `{island}.cdc.mfd.acessa.a_htl_booking_payments` | `a_htl_booking_payments` | payments-processing-service (`PaymentsCdcConsumer`) |
| `{island}.cdc.mfd.acessa.a_htl_financial_transactions` | `a_htl_financial_transactions` | accounting-service (`MfdTransactionListener`) |
| `{island}.cdc.mfd.acessa.a_htl_folios` | `a_htl_folios` | accounting-service (`FolioTransactionListener`) |
| `{island}.cdc.mfd.acessa.a_htl_folios_transactions` | `a_htl_folios_transactions` | accounting-service (`FolioTransactionsListener`) |
| `{island}.cdc.mfd.acessa.a_htl_booking_rooms` | `a_htl_booking_rooms` | accounting-service (`BookingRoomListenerService`) |
| `{island}.cdc.mfd.acessa.a_htl_addons` | `a_htl_addons` | accounting-service (`AddonListenerService`) |
| `{island}.cdc.mfd.acessa.a_htl_custom_items` | `a_htl_custom_items` | accounting-service |
| `{island}.cdc.mfd.acessa.a_htl_inventory_products` | `a_htl_inventory_products` | accounting-service |
| `{island}.cdc.mfd.acessa.a_htl_fees` | `a_htl_fees` | accounting-service (`FeesListenerService`) |
| `{island}.cdc.mfd.acessa.a_htl_taxes` | `a_htl_taxes` | accounting-service |
| `{island}.cdc.mfd.acessa.a_htl_property` | `a_htl_property` | accounting-service (`PropertyListenerService`) |
| `{island}.cdc.mfd.acessa.a_htl_bookings` | `a_htl_bookings` | accounting-service (`BookingListenerService`) |
| `{island}.cdc.mfd.acessa.a_htl_group_profiles` | `a_htl_group_profiles` | accounting-service (`GroupProfileListenerService`) |
| `{island}.cdc.mfd.acessa.a_htl_folio_configurations` | `a_htl_folio_configurations` | accounting-service |
| `{island}.cdc.mfd.acessa.a_htl_configuration_sources` | `a_htl_configuration_sources` | accounting-service |
| `{island}.cdc.mfd.acessa.a_htl_folios_transaction_types` | `a_htl_folios_transaction_types` | accounting-service |
| `{island}.cdc.mfd.acessa.a_htl_manually_changed_folio_config` | `a_htl_manually_changed_folio_config` | accounting-service |
| `{island}.cdc.mfd.acessa.accounts_gateways` | `accounts_gateways` | payments-configuration-service (`AccountsGatewaysConsumer`) |
| `{island}.cdc.mfd.acessa.property_features` | `property_features` | payments-configuration-service (`PropertyFeaturesConsumer`) |
| `{island}.cdc.mfd.acessa.booking_engine_whitelisted_domains` | `booking_engine_whitelisted_domains` | payments-configuration-service (`WhitelistedDomainsConsumer`) |

## 5.2 Domain Event Topics

### Service-to-Service Domain Events

| Topic Pattern | Producer | Consumer | Purpose |
|---|---|---|---|
| `{island}.service.mfd.events.payments` | payments-processing-service (outbox) | accounting-service (`PaymentEventsListener`) | Payment domain events (PaymentEvent protobuf) |
| `{island}.service.mfd.events.reservations` | MFD | accounting-service (`ReservationEventListener`) | Reservation events |
| `{island}.service.mfd.events.reservations.night_audit` | MFD | accounting-service (`ReservationNightAuditEventListener`) | Night audit events |
| `{island}.service.mfd.events.group_profile` | MFD | accounting-service (`GroupProfileEventListener`) | Group profile events |
| `{island}.service.mfd.events.house_account` | MFD | accounting-service (`HouseAccountEventListener`) | House account events |
| `{island}.service.accounting.transactions` | accounting-service | (downstream consumers) | Transaction events |
| `{island}.service.accounting.trial_balance` | accounting-service | (downstream consumers) | Trial balance events |
| `{island}.service.accounting.pending_transactions` | accounting-service | (downstream consumers) | Pending transaction sync |
| `{island}.service.accounting.transaction_events` | accounting-service | accounting-service (`TransactionEventsListener` — internal reprocessing) | Transaction event processing |
| `{island}.service.accounting.events` | accounting-service | accounting-service (`AccountingEventListener`, `SuccessfulAccountingEventListener`) | Accounting domain events |
| `{island}.service.accounting.source_balance` | accounting-service | (downstream consumers) | Source balance updates |
| `{island}.service.accounting.accounts_receivable_ledgers` | accounting-service | (downstream consumers) | AR ledger events |
| `{island}.service.accounting.mfd_fees_by_property` | accounting-service | (downstream consumers) | Fee sync by property |
| `{island}.service.accounting.mfd_taxes_by_property` | accounting-service | (downstream consumers) | Tax sync by property |
| `{island}.service.accounting.mfd_transaction_custom_codes` | accounting-service | (downstream consumers) | Custom code sync |
| `{island}.service.payments-configuration-service.events` | payments-configuration-service (outbox) | (downstream consumers) | PCS domain events |
| `{island}.service.payments-configuration-service.jobs` | payments-configuration-service | payments-configuration-service (`JobConsumer`) | Internal job processing |
| `{island}.service.payments-configuration-service.payment-methods-events` | payments-configuration-service | (downstream consumers) | Payment method change events |
| `{island}.dataset.payments.methods` | (upstream) | payments-configuration-service (`PaymentMethodsConsumer`) | Payment methods dataset |
| `{island}.service.notification.notifications` | payments-configuration-service (outbox) | notification-service | Notification dispatch |

### Webhook / External Event Topics

| Topic Pattern | Producer | Consumer | Purpose |
|---|---|---|---|
| `{island}.service.stripe-webhook.capital` | (Stripe webhook ingress) | payments-configuration-service (`StripeCapitalOfferWebhookConsumer`) | Stripe Capital offers |
| `{island}.service.dlocal-webhook.account` | (dLocal webhook ingress) | payments-configuration-service (`AccountWebhooksConsumer`) | dLocal account webhooks |

## 5.3 DLQ Topics

| Topic Pattern | Producer | Consumer | Purpose |
|---|---|---|---|
| `{island}.service.accounting.invalid_mfd_outbox_events` | accounting-service (`MfdOutboxDlqProducer`) | accounting-service (`MfdOutboxDlqListener`) | Retry failed MFD outbox events |
| `{island}.service.accounting.invalid_domain_events` | accounting-service | accounting-service (`InvalidDomainEventListener`) | Retry failed domain events |
| `{island}.service.accounting.invalid_night_audit_events` | accounting-service | accounting-service (`InvalidNightAuditEventListener`) | Retry failed night audit events |
| `{island}.service.accounting.invalid_transaction_events` | accounting-service | accounting-service (`InvalidTransactionEventListener`) | Retry failed transaction events |
| `{island}.service.data.acessa.a_htl_property_profile.filtered` | (data pipeline) | accounting-service (`PropertyProfileListener`) | Filtered property profile updates |
