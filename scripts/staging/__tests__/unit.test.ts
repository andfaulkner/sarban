import { describe, it, expect, vi, beforeEach } from 'vitest';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const WORKSPACE = join(__dirname, '..', '..', '..');
const HOTELS_CSV = join(WORKSPACE, 'tests', 'mock-data', 'example-hotels.csv');
const NAMES_FILE = join(WORKSPACE, 'tests', 'mock-data', 'example-names.txt');

// ---------------------------------------------------------------------------
// property-selector.js (loadProperties, randomGuestName)
// We import the actual module since it only reads files — no Chrome needed.
// ---------------------------------------------------------------------------

const { loadProperties, randomGuestName } = await import(
  '../shared/property-selector.js'
);

describe('loadProperties', () => {
  it('returns an array of staging properties', () => {
    const props = loadProperties();
    expect(props.length).toBeGreaterThan(0);
    for (const p of props) {
      expect(p.env).toBe('Stage');
    }
  });

  it('every property has required fields', () => {
    const props = loadProperties();
    for (const p of props) {
      expect(p.name).toBeTruthy();
      expect(p.propertyId).toBeTruthy();
      expect(p.url).toBeTruthy();
      expect(p.domain).toBeTruthy();
      expect(typeof p.pbl).toBe('boolean');
    }
  });

  it('filters PBL-only when requested', () => {
    const all = loadProperties();
    const pblOnly = loadProperties({ pblOnly: true });
    expect(pblOnly.length).toBeGreaterThan(0);
    expect(pblOnly.length).toBeLessThanOrEqual(all.length);
    for (const p of pblOnly) {
      expect(p.pbl).toBe(true);
    }
  });

  it('excludes BROKEN and DO NOT TOUCH properties', () => {
    const props = loadProperties();
    for (const p of props) {
      expect(p.name).not.toContain('BROKEN');
      expect(p.name).not.toContain('DO NOT TOUCH');
    }
  });

  it('deduplicates by propertyId', () => {
    const props = loadProperties();
    const ids = props.map((p: any) => p.propertyId);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it('derives domain from URL correctly', () => {
    const props = loadProperties();
    const us1 = props.find((p: any) => p.region === 'US1');
    const us2 = props.find((p: any) => p.region === 'US2');
    if (us1) expect(us1.domain).toBe('hotels.cloudbeds-stage.com');
    if (us2) expect(us2.domain).toBe('us2.cloudbeds-stage.com');
  });

  it('includes known PBL property "Home sweet home" (177070)', () => {
    const props = loadProperties({ pblOnly: true });
    const home = props.find((p: any) => p.propertyId === '177070');
    expect(home).toBeDefined();
    expect(home.name).toContain('Home sweet home');
    expect(home.pbl).toBe(true);
  });
});

describe('loadProperties payment options', () => {
  it('every property has paymentOptions with exactly the six keys as booleans and a numeric optionCount', () => {
    const props = loadProperties();
    for (const p of props) {
      expect(Object.keys(p.paymentOptions).sort()).toEqual(
        ['affirm', 'bank-transfer', 'co-badged', 'oxxo', 'paypal', 'wallets'].sort(),
      );
      for (const key of Object.keys(p.paymentOptions)) {
        expect(typeof p.paymentOptions[key]).toBe('boolean');
      }
      expect(p.optionCount).toBe(Object.values(p.paymentOptions).filter(Boolean).length);
    }
  });

  it('a blank payment-option column yields false (property 177070)', () => {
    const props = loadProperties({ pblOnly: true });
    const home = props.find((p: any) => p.propertyId === '177070');
    expect(home).toBeDefined();
    expect(home.paymentOptions['co-badged']).toBe(false);
    expect(home.paymentOptions['bank-transfer']).toBe(true);
    expect(home.optionCount).toBe(1);
  });
});

describe('loadProperties env=prod', () => {
  it('returns only Prod rows', () => {
    const props = loadProperties({ env: 'prod' });
    expect(props.length).toBeGreaterThan(0);
    for (const p of props) {
      expect(p.env).toBe('Prod');
    }
  });
});

describe('randomGuestName', () => {
  it('returns first, last, and email', () => {
    const guest = randomGuestName();
    expect(guest.first).toBeTruthy();
    expect(guest.last).toBeTruthy();
    expect(guest.email).toBeTruthy();
  });

  it('email is lowercase and ends with @test-cloudbeds.com', () => {
    for (let i = 0; i < 10; i++) {
      const guest = randomGuestName();
      expect(guest.email).toBe(guest.email.toLowerCase());
      expect(guest.email).toMatch(/@test-cloudbeds\.com$/);
    }
  });

  it('email has no apostrophes', () => {
    for (let i = 0; i < 20; i++) {
      const guest = randomGuestName();
      expect(guest.email).not.toContain("'");
    }
  });

  it('produces different names over multiple calls', () => {
    const names = new Set<string>();
    for (let i = 0; i < 20; i++) {
      names.add(randomGuestName().first);
    }
    expect(names.size).toBeGreaterThan(1);
  });
});

// ---------------------------------------------------------------------------
// reservation-api.js (getReservations, createReservation)
// Mock fetchJson to avoid Chrome dependency.
// ---------------------------------------------------------------------------

vi.mock('../shared/chrome-api.js', () => ({
  runJsInChrome: vi.fn(),
  fetchJson: vi.fn(),
}));

const { fetchJson } = await import('../shared/chrome-api.js');
const { getReservations, getReservationDetail, createReservation } = await import(
  '../shared/reservation-api.js'
);

const mockFetchJson = fetchJson as ReturnType<typeof vi.fn>;

describe('getReservationDetail', () => {
  beforeEach(() => {
    mockFetchJson.mockReset();
  });

  it('maps booking_rooms and property_id', async () => {
    mockFetchJson.mockResolvedValue({
      success: true,
      property_id: '177070',
      guest_email: 'a@b.com',
      first_name: 'Ann',
      last_name: 'Lee',
      booking_rooms: [{ id: 'BR1', room_identifier: 'ABC', room_type_name: 'Deluxe' }],
    });

    const result = await getReservationDetail('hotels.cloudbeds-stage.com', '177070', 'R1');

    expect(mockFetchJson).toHaveBeenCalledWith(
      'hotels.cloudbeds-stage.com',
      '/connect/reservations/get_reservation',
      { id: 'R1', property_id: '177070', is_identifier: 'false', include_requirements_data: 'false' },
    );
    expect(result.propertyId).toBe('177070');
    expect(result.rooms).toEqual([{ id: 'BR1', roomName: 'ABC', roomType: 'Deluxe' }]);
    expect(result.guestEmail).toBe('a@b.com');
    expect(result.guestName).toBe('Ann Lee');
  });

  it('throws on API failure', async () => {
    mockFetchJson.mockResolvedValue({ success: false });
    await expect(
      getReservationDetail('hotels.cloudbeds-stage.com', '177070', 'R1'),
    ).rejects.toThrow('get_reservation failed');
  });

  it('returns empty propertyId when absent', async () => {
    mockFetchJson.mockResolvedValue({ success: true, booking_rooms: [] });
    const result = await getReservationDetail('hotels.cloudbeds-stage.com', '177070', 'R1');
    expect(result.propertyId).toBe('');
  });
});

describe('getReservations', () => {
  beforeEach(() => {
    mockFetchJson.mockReset();
  });

  it('returns mapped reservations from API response', async () => {
    mockFetchJson.mockResolvedValue({
      success: true,
      aaData: [
        {
          id: 'R001',
          property_id: '177070',
          customer_name: 'John Doe',
          first_name: 'John',
          last_name: 'Doe',
          status: 'confirmed',
          checkin_date: '2026-05-10',
          checkout_date: '2026-05-12',
          balance_due: '150',
          grand_total: '300',
          room_types_names: 'Standard',
        },
        {
          id: 'R002',
          first_name: 'Jane',
          last_name: 'Smith',
          status: 'checked_in',
          checkin_date: '2026-05-08',
          checkout_date: '2026-05-11',
          balance_due: '0',
          grand_total: '200',
          room_types_names: 'Deluxe',
        },
      ],
    });

    const result = await getReservations('hotels.cloudbeds-stage.com', '177070');

    expect(mockFetchJson).toHaveBeenCalledWith(
      'hotels.cloudbeds-stage.com',
      '/connect/reservations/get_reservations',
      { property_id: '177070', 'propertyIds[]': '177070', 'roomsData[0]': 'room_numbers', iDisplayLength: '100', iDisplayStart: '0' },
    );

    expect(result).toHaveLength(2);

    expect(result[0].id).toBe('R001');
    expect(result[0].guestName).toBe('John Doe');
    expect(result[0].status).toBe('confirmed');
    expect(result[0].checkIn).toBe('2026-05-10');
    expect(result[0].checkOut).toBe('2026-05-12');
    expect(result[0].balance).toBe(150);
    expect(result[0].propertyId).toBe('177070');

    expect(result[1].id).toBe('R002');
    expect(result[1].guestName).toBe('Jane Smith');
  });

  it('passes status filter when provided', async () => {
    mockFetchJson.mockResolvedValue({ success: true, aaData: [] });

    await getReservations('hotels.cloudbeds-stage.com', '177070', {
      status: 'confirmed',
      pageSize: 5,
    });

    expect(mockFetchJson).toHaveBeenCalledWith(
      'hotels.cloudbeds-stage.com',
      '/connect/reservations/get_reservations',
      { property_id: '177070', 'propertyIds[]': '177070', 'roomsData[0]': 'room_numbers', iDisplayLength: '5', iDisplayStart: '0', status: 'confirmed' },
    );
  });

  it('throws on API failure', async () => {
    mockFetchJson.mockResolvedValue({ success: false, message: 'Unauthorized' });
    await expect(
      getReservations('hotels.cloudbeds-stage.com', '177070'),
    ).rejects.toThrow('get_reservations failed');
  });

  it('handles data array fallback when aaData is absent', async () => {
    mockFetchJson.mockResolvedValue({
      success: true,
      data: [
        {
          id: 'ALT_R1',
          customer_name: 'Bob Jones',
          first_name: 'Bob',
          last_name: 'Jones',
          status: 'confirmed',
          checkin_date: '2026-06-01',
          checkout_date: '2026-06-03',
          balance_due: '200',
        },
      ],
    });

    const result = await getReservations('hotels.cloudbeds-stage.com', '177070');

    expect(result[0].id).toBe('ALT_R1');
    expect(result[0].guestName).toBe('Bob Jones');
    expect(result[0].checkIn).toBe('2026-06-01');
    expect(result[0].checkOut).toBe('2026-06-03');
    expect(result[0].balance).toBe(200);
  });
});

describe('createReservation', () => {
  beforeEach(() => {
    mockFetchJson.mockReset();
  });

  it('sends correct fields and returns data', async () => {
    mockFetchJson.mockResolvedValue({
      success: true,
      data: { reservationID: 'NEW_R1', status: 'confirmed' },
    });

    const result = await createReservation('hotels.cloudbeds-stage.com', {
      propertyId: '177070',
      roomTypeId: '198938',
      checkIn: '2026-05-10',
      checkOut: '2026-05-12',
      firstName: 'Test',
      lastName: 'Guest',
      email: 'test@test.com',
    });

    expect(mockFetchJson).toHaveBeenCalledWith(
      'hotels.cloudbeds-stage.com',
      '/connect/reservations/add_reservation',
      {
        property_id: '177070',
        room_type_id: '198938',
        start_date: '2026-05-10',
        end_date: '2026-05-12',
        guest_first_name: 'Test',
        guest_last_name: 'Guest',
        guest_email: 'test@test.com',
      },
    );

    expect(result.reservationID).toBe('NEW_R1');
    expect(result.status).toBe('confirmed');
  });

  it('throws on API failure', async () => {
    mockFetchJson.mockResolvedValue({ success: false, message: 'Room not available' });
    await expect(
      createReservation('hotels.cloudbeds-stage.com', {
        propertyId: '177070',
        roomTypeId: '198938',
        checkIn: '2026-05-10',
        checkOut: '2026-05-12',
        firstName: 'Test',
        lastName: 'Guest',
        email: 'test@test.com',
      }),
    ).rejects.toThrow('add_reservation failed');
  });
});

// ---------------------------------------------------------------------------
// CSV integrity checks — make sure the mock data file is well-formed
// ---------------------------------------------------------------------------

describe('example-hotels.csv integrity', () => {
  const csv = readFileSync(HOTELS_CSV, 'utf-8');
  const lines = csv.split('\n').filter((l: string) => l.trim());
  const header = lines[0].split(',');

  it('has expected header columns', () => {
    expect(header).toContain('Name');
    expect(header).toContain('Env');
    expect(header).toContain('Region');
    expect(header).toContain('PropertyId');
    expect(header).toContain('URL');
    expect(header).toContain('Gateway');
    expect(header).toContain('Country');
    expect(header).toContain('PBL');
  });

  it('has at least 10 data rows', () => {
    expect(lines.length).toBeGreaterThan(10);
  });

  it('all Stage rows have a URL', () => {
    const envIdx = header.indexOf('Env');
    const urlIdx = header.indexOf('URL');
    for (let i = 1; i < lines.length; i++) {
      const fields = lines[i].split(',');
      if (fields[envIdx] === 'Stage' && fields[0] && !fields[0].includes('BROKEN')) {
        expect(fields[urlIdx]).toBeTruthy();
      }
    }
  });
});

describe('example-names.txt integrity', () => {
  const names = readFileSync(NAMES_FILE, 'utf-8').trim().split('\n');

  it('has at least 100 names', () => {
    expect(names.length).toBeGreaterThan(100);
  });

  it('every line has first and last name', () => {
    for (const line of names) {
      const parts = line.trim().split(/\s+/);
      expect(parts.length).toBeGreaterThanOrEqual(2);
    }
  });
});

// ---------------------------------------------------------------------------
// chrome-api.js (parseApiResponse) — real module via importActual since
// chrome-api.js is mocked above for the reservation-api tests.
// ---------------------------------------------------------------------------

const realChromeApi = await vi.importActual<
  typeof import('../shared/chrome-api.js')
>('../shared/chrome-api.js');

describe('parseApiResponse', () => {
  it('parses a valid JSON body', () => {
    expect(realChromeApi.parseApiResponse('{"success":true,"data":[]}')).toEqual({
      success: true,
      data: [],
    });
  });

  it('classifies an HTML page (expired session redirect) as session_expired', () => {
    const html =
      '<!DOCTYPE html>\n<html>\n<head>\n' +
      '<title>Cloudbeds.com - Soluções online para hotéis e pousadas</title>\n';
    const result = realChromeApi.parseApiResponse(html);
    expect(result.success).toBe(false);
    expect(result.error).toBe('session_expired');
    expect(result.htmlTitle).toContain('Soluções online');
  });

  it('classifies an <html> body without a doctype as session_expired', () => {
    const result = realChromeApi.parseApiResponse('<html lang="en"><body>login</body></html>');
    expect(result.success).toBe(false);
    expect(result.error).toBe('session_expired');
  });

  it('throws Non-JSON response for other garbage', () => {
    expect(() => realChromeApi.parseApiResponse('ERROR: something broke')).toThrow(
      /Non-JSON response/,
    );
  });
});

// ---------------------------------------------------------------------------
// CLI script syntax — verify the main scripts parse without errors
// ---------------------------------------------------------------------------

describe('script syntax', () => {
  // Spawning `node -c` can exceed the default 5s timeout when the full suite
  // runs in parallel — give these shell-outs extra headroom.
  it('create-pay-by-link.js parses', async () => {
    const { execSync } = await import('node:child_process');
    expect(() =>
      execSync('node -c scripts/staging/create-pay-by-link.js', { encoding: 'utf-8' }),
    ).not.toThrow();
  }, 20_000);

  it('create-reservation.js parses', async () => {
    const { execSync } = await import('node:child_process');
    expect(() =>
      execSync('node -c scripts/staging/create-reservation.js', { encoding: 'utf-8' }),
    ).not.toThrow();
  }, 20_000);

  it('cb dispatches create-pbl to Node.js', async () => {
    const { readFileSync } = await import('node:fs');
    const cb = readFileSync(join(WORKSPACE, 'cb'), 'utf-8');
    expect(cb).toContain('create-pay-by-link.js');
    expect(cb).not.toContain('create-pay-by-link.py');
    expect(cb).not.toContain('create-pay-by-link.mjs');
  });

  it('cb dispatches create-reservation to Node.js', async () => {
    const { readFileSync } = await import('node:fs');
    const cb = readFileSync(join(WORKSPACE, 'cb'), 'utf-8');
    expect(cb).toContain('create-reservation.js');
    expect(cb).not.toContain('create-reservation.sh');
    expect(cb).not.toContain('create-reservation.mjs');
  });

  it('cb has quick-create case labels for stage and prod PBL creation', async () => {
    const { readFileSync } = await import('node:fs');
    const cb = readFileSync(join(WORKSPACE, 'cb'), 'utf-8');
    expect(cb).toContain('create-pbl-quick-stage)');
    expect(cb).toContain('create-pbl-quick-prod)');
  });
});

// ---------------------------------------------------------------------------
// gateway-check.js
// ---------------------------------------------------------------------------

import { apiHostFor, isProcessorReadyForPbl, summarizeProcessors, checkPblGateway } from '../shared/gateway-check.js';
import { parsePaymentOptions, rankQuickCandidates, planOptionCover, PAYMENT_OPTIONS } from '../shared/pbl-quick.js';

describe('gateway-check', () => {
  const carrotFarm = {
    name: 'StripePlatformGateway',
    enabled: true,
    status: 'INCOMPLETE',
    gatewayOptions: { data: { verificationInfo: { status: { chargesEnabled: false } } } },
  };

  it('maps domains to API hosts', () => {
    expect(apiHostFor('us2.cloudbeds-stage.com')).toBe('api.us2.cloudbeds-stage.com');
    expect(apiHostFor('hotels.cloudbeds-stage.com')).toBe('api.us1.cloudbeds-stage.com');
  });

  it('maps prod domains to prod API hosts', () => {
    expect(apiHostFor('hotels.cloudbeds.com')).toBe('api.us1.cloudbeds.com');
    expect(apiHostFor('us2.cloudbeds.com')).toBe('api.us2.cloudbeds.com');
  });

  it('isProcessorReadyForPbl', () => {
    expect(isProcessorReadyForPbl({ name: 'DLocalGateway', enabled: true, status: 'VERIFIED' })).toBe(true);
    expect(isProcessorReadyForPbl(carrotFarm)).toBe(false);
    const chargesOn = { ...carrotFarm, gatewayOptions: { data: { verificationInfo: { status: { chargesEnabled: true } } } } };
    expect(isProcessorReadyForPbl(chargesOn)).toBe(true);
    expect(isProcessorReadyForPbl({ name: 'PayPalGateway', enabled: true, status: 'VERIFIED' })).toBe(false);
    expect(isProcessorReadyForPbl({ name: 'DLocalGateway', enabled: false, status: 'VERIFIED' })).toBe(false);
    expect(isProcessorReadyForPbl(undefined)).toBe(false);
  });

  it('summarizeProcessors', () => {
    expect(summarizeProcessors({ processor: [] })).toBe('(no processors)');
    expect(summarizeProcessors({ processor: [carrotFarm] })).toBe('StripePlatformGateway:INCOMPLETE (charges disabled)');
  });

  it('checkPblGateway reports not ready for an unverified gateway', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ processor: [carrotFarm] }) }));
    try {
      const result = await checkPblGateway('us2.cloudbeds-stage.com', '8950676568145972');
      expect(result.ready).toBe(false);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('checkPblGateway returns unknown on network error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('boom')));
    try {
      const result = await checkPblGateway('us2.cloudbeds-stage.com', '1');
      expect(result).toEqual({ ready: null, summary: 'boom' });
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

// ---------------------------------------------------------------------------
// pbl-quick.js
// ---------------------------------------------------------------------------

describe('parsePaymentOptions', () => {
  it('parses a comma/space list, lowercased and trimmed', () => {
    expect(parsePaymentOptions('PayPal, wallets')).toEqual(['paypal', 'wallets']);
  });

  it('"all" expands to every key in PAYMENT_OPTIONS order', () => {
    expect(parsePaymentOptions('all')).toEqual(PAYMENT_OPTIONS.map((o) => o.key));
  });

  it('throws on an unknown key with the valid list in the message', () => {
    expect(() => parsePaymentOptions('bogus')).toThrow(/Unknown payment option "bogus"\. Valid: /);
  });
});

describe('rankQuickCandidates', () => {
  const mk = (overrides: any) => ({
    propertyId: '1', pbl: true, mode: 'Test', gateway: 'DLocal', optionCount: 0, ...overrides,
  });

  it('drops pbl:false and mode:"Live"', () => {
    const props = [
      mk({ propertyId: 'a', pbl: false }),
      mk({ propertyId: 'b', mode: 'Live' }),
      mk({ propertyId: 'c' }),
    ];
    expect(rankQuickCandidates(props).map((p: any) => p.propertyId)).toEqual(['c']);
  });

  it('orders by optionCount descending', () => {
    const props = [mk({ propertyId: 'a', optionCount: 1 }), mk({ propertyId: 'b', optionCount: 3 })];
    expect(rankQuickCandidates(props).map((p: any) => p.propertyId)).toEqual(['b', 'a']);
  });

  it('breaks optionCount ties in favor of Stripe Platform (CBPay)', () => {
    const props = [
      mk({ propertyId: 'a', optionCount: 2, gateway: 'DLocal' }),
      mk({ propertyId: 'b', optionCount: 2, gateway: 'Stripe Platform (CBPay)' }),
    ];
    expect(rankQuickCandidates(props).map((p: any) => p.propertyId)).toEqual(['b', 'a']);
  });

  it('is stable for remaining ties', () => {
    const props = [mk({ propertyId: 'a', optionCount: 1 }), mk({ propertyId: 'b', optionCount: 1 })];
    expect(rankQuickCandidates(props).map((p: any) => p.propertyId)).toEqual(['a', 'b']);
  });
});

describe('planOptionCover', () => {
  const mk = (id: string, opts: Record<string, boolean>, gateway = 'DLocal') => ({
    propertyId: id,
    pbl: true,
    mode: 'Test',
    gateway,
    paymentOptions: opts,
    optionCount: Object.values(opts).filter(Boolean).length,
  });

  it('a property with all requested options yields a one-entry plan', () => {
    const props = [mk('a', { wallets: true, paypal: true })];
    const { plan, uncovered } = planOptionCover(props, ['wallets', 'paypal']);
    expect(plan).toEqual([{ property: props[0], options: ['wallets', 'paypal'] }]);
    expect(uncovered).toEqual([]);
  });

  it('two properties each with half the options yield two entries', () => {
    const a = mk('a', { wallets: true, paypal: true, affirm: false, 'bank-transfer': false });
    const b = mk('b', { wallets: false, paypal: false, affirm: true, 'bank-transfer': true });
    const { plan, uncovered } = planOptionCover([a, b], ['wallets', 'paypal', 'affirm', 'bank-transfer']);
    expect(plan).toEqual([
      { property: a, options: ['wallets', 'paypal'] },
      { property: b, options: ['affirm', 'bank-transfer'] },
    ]);
    expect(uncovered).toEqual([]);
  });

  it('a requested option nobody has lands in uncovered', () => {
    const a = mk('a', { wallets: true, paypal: false });
    const { plan, uncovered } = planOptionCover([a], ['wallets', 'paypal']);
    expect(plan).toEqual([{ property: a, options: ['wallets'] }]);
    expect(uncovered).toEqual(['paypal']);
  });

  it('onePerOption yields one entry per requested option', () => {
    const a = mk('a', { wallets: true, paypal: true });
    const { plan, uncovered } = planOptionCover([a], ['wallets', 'paypal'], { onePerOption: true });
    expect(plan).toEqual([
      { property: a, options: ['wallets'] },
      { property: a, options: ['paypal'] },
    ]);
    expect(uncovered).toEqual([]);
  });
});
