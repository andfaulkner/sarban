/**
 * Reservation API helpers — fetch and create reservations via Chrome session.
 */

import { fetchJson } from "./chrome-api.js";

/**
 * Fetch reservations for a property.
 *
 * The connect API returns { success, aaData: [...], iTotalDisplayRecords }.
 * Each item has: id, customer_name, first_name, last_name, checkin_date,
 * checkout_date, status, balance_due, grand_total, room_types_names.
 * propertyIds[] is required: multi-property orgs otherwise return sibling properties' reservations.
 *
 * @param {string} domain
 * @param {string} propertyId
 * @param {object} [opts]
 * @param {string} [opts.status] - confirmed, checked_in, checked_out, canceled, no_show
 * @param {number} [opts.pageSize=20]
 * @returns {Promise<Array<{id: string, guestName: string, status: string, checkIn: string, checkOut: string, balance: number, roomTypes: string}>>}
 */
export async function getReservations(domain, propertyId, opts = {}) {
  const { status, pageSize = 100 } = opts;
  const fields = {
    property_id: propertyId,
    "propertyIds[]": propertyId,
    "roomsData[0]": "room_numbers",
    iDisplayLength: String(pageSize),
    iDisplayStart: "0",
  };
  if (status) fields.status = status;

  const data = await fetchJson(domain, "/connect/reservations/get_reservations", fields);

  if (!data.success) {
    throw new Error(`get_reservations failed: ${JSON.stringify(data)}`);
  }

  const rows = data.aaData || data.data || [];

  return rows.map((r) => ({
    id: r.id,
    guestName: r.customer_name || `${r.first_name || ""} ${r.last_name || ""}`.trim(),
    firstName: r.first_name,
    lastName: r.last_name,
    status: r.status,
    checkIn: r.checkin_date,
    checkOut: r.checkout_date,
    balance: parseFloat(r.balance_due) || 0,
    grandTotal: parseFloat(r.grand_total) || 0,
    roomTypes: r.room_types_names || "",
    nights: r.nights,
    propertyId: r.property_id,
  }));
}

/**
 * Fetch full reservation detail including booking_rooms (for room IDs).
 *
 * POST /connect/reservations/get_reservation with url-encoded body:
 *   id=<reservationId>&property_id=<propertyId>
 *
 * Returns the full reservation object with booking_rooms[].id (= reservation_room_id).
 *
 * @param {string} domain
 * @param {string} propertyId
 * @param {string} reservationId
 * @returns {Promise<{rooms: Array<{id: string, roomName: string, roomType: string}>, guestEmail: string, guestName: string, propertyId: string}>}
 */
export async function getReservationDetail(domain, propertyId, reservationId) {
  const data = await fetchJson(domain, "/connect/reservations/get_reservation", {
    id: reservationId,
    property_id: propertyId,
    is_identifier: "false",
    include_requirements_data: "false",
  });

  if (!data.success) {
    throw new Error(`get_reservation failed: ${JSON.stringify(data)}`);
  }

  const rooms = (data.booking_rooms || []).map((rm) => ({
    id: rm.id,
    roomName: rm.room_identifier || rm.room_name || "",
    roomType: rm.room_type_name || rm.room_group || "",
  }));

  return {
    rooms,
    guestEmail: data.guest_email || data.email || "",
    guestName: data.customer_name || `${data.first_name || ""} ${data.last_name || ""}`.trim(),
    propertyId: data.property_id || "",
  };
}

/**
 * Fetch the room types available on a property.
 */
export async function getRoomTypes(domain, propertyId) {
  const data = await fetchJson(domain, "/connect/room_types/get_room_types", {
    property_id: propertyId,
  });

  if (!data.success) {
    throw new Error(`get_room_types failed: ${JSON.stringify(data)}`);
  }

  return (data.data || []).map((rt) => ({
    id: rt.roomTypeID || rt.room_type_id || rt.id,
    name: rt.roomTypeName || rt.room_type_name || rt.name || "Unknown",
    maxGuests: rt.maxGuests || rt.max_guests || "",
  }));
}

/**
 * Create a reservation on a property.
 * @param {string} domain
 * @param {object} params
 * @param {string} params.propertyId
 * @param {string} params.roomTypeId
 * @param {string} params.checkIn - YYYY-MM-DD
 * @param {string} params.checkOut - YYYY-MM-DD
 * @param {string} params.firstName
 * @param {string} params.lastName
 * @param {string} params.email
 * @returns {Promise<object>} Parsed API response
 */
export async function createReservation(domain, params) {
  const fields = {
    property_id: params.propertyId,
    room_type_id: params.roomTypeId,
    start_date: params.checkIn,
    end_date: params.checkOut,
    guest_first_name: params.firstName,
    guest_last_name: params.lastName,
    guest_email: params.email,
  };

  const data = await fetchJson(domain, "/connect/reservations/add_reservation", fields);

  if (!data.success) {
    throw new Error(`add_reservation failed: ${JSON.stringify(data)}`);
  }

  return data.data;
}
