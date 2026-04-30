# Staging Test Tools

CLI tools for creating test data on Cloudbeds staging properties. All tools execute API calls through your authenticated Chrome browser session — no API keys or tokens needed.

## Setup (one-time)

**macOS:** Chrome > View > Developer > Allow JavaScript from Apple Events

**Linux:** Start Chrome with `--remote-debugging-port=9222`

You must be logged into staging in Chrome with a tab open on the target property's domain (e.g. `hotels.cloudbeds-stage.com`).

## Create a Pay By Link

```bash
# Wizard mode — walks through property → reservation → amount → email
./cb create-pbl

# Direct mode
./cb create-pbl \
  --property-id 177070 \
  --reservation-room-id 39191110 \
  --amount 50 \
  --email guest@example.com

# Auth hold instead of charge, 10-day expiry
./cb create-pbl \
  --property-id 177070 \
  --reservation-room-id 39191110 \
  --amount 200 \
  --email guest@example.com \
  --auth-payment \
  --expires-after 10
```

### Options

| Flag | Required | Default | Description |
|------|----------|---------|-------------|
| `--property-id` | Yes (CLI) | — | Property ID |
| `--reservation-room-id` | Yes (CLI) | — | Reservation room ID |
| `--amount` | Yes (CLI) | — | Amount in property currency |
| `--email` | Yes (CLI) | — | Guest email |
| `--expires-after` | No | 5 | Days until expiry (0-30) |
| `--description` | No | — | Private note |
| `--auth-payment` | No | false | Auth (hold) instead of charge |
| `--folio-id` | No | 0 | Folio ID |
| `--inventory-type` | No | reservation_room | reservation_room, reservation, group_profile, house_account, accounts_receivable_ledger |
| `--domain` | No | auto | Override base domain |

### PBL-Enabled Staging Properties

These properties have PBL enabled (`PBL=TRUE` in example-hotels.csv):

| Property | ID | Region | Gateway | Country |
|----------|-----|--------|---------|---------|
| Home sweet home | 177070 | US1 | Adyen (CBPay) | PT |
| Godzilla Drunk | 176970 | US1 | Adyen (CBPay) | ES |
| Grand Lorem Hotel and Casino | 193314 | US1 | Adyen (CBPay) | US |
| Quon Bruce | 3325886182199318 | US2 | Adyen (CBPay) | PT |

Run `./cb create-pbl` (wizard mode) to see the full list.

## Create a Reservation

```bash
# Wizard mode — walks through property → room type → dates → guest info
./cb create-reservation

# Direct mode
./cb create-reservation \
  --property-id 177070 \
  --room-type-id 198938 \
  --checkin 2026-05-10 \
  --checkout 2026-05-12

# With explicit guest info
./cb create-reservation \
  --property-id 177070 \
  --room-type-id 198938 \
  --checkin 2026-05-10 \
  --checkout 2026-05-12 \
  --guest-first John \
  --guest-last Doe \
  --guest-email john@test.com
```

### Options

| Flag | Required | Default | Description |
|------|----------|---------|-------------|
| `--property-id` | Yes (CLI) | — | Property ID |
| `--room-type-id` | Yes (CLI) | — | Room type ID |
| `--checkin` | Yes (CLI) | — | Check-in date (YYYY-MM-DD) |
| `--checkout` | Yes (CLI) | — | Check-out date (YYYY-MM-DD) |
| `--guest-first` | No | random | Guest first name |
| `--guest-last` | No | random | Guest last name |
| `--guest-email` | No | generated | Guest email |
| `--domain` | No | auto | Override base domain |

## How It Works

These tools execute `fetch()` calls inside your Chrome browser tab, piggybacking on the authenticated session cookies. The MFD connect API requires session auth (Bearer tokens alone get rejected at the nginx level).

**macOS path:** AppleScript `execute javascript` in Chrome, with fire-and-poll for async results.

**Linux/fallback:** Chrome DevTools Protocol via raw WebSocket to `localhost:9222`.

The domain is auto-detected from `example-hotels.csv` — US1 properties use `hotels.cloudbeds-stage.com`, US2 properties use `us2.cloudbeds-stage.com`.

## Shared Libraries

| Module | Exports |
|--------|---------|
| `scripts/lib/chrome-api.js` | `runJsInChrome()`, `fetchJson()` — Chrome execution (AppleScript + CDP) |
| `scripts/lib/property-selector.js` | `loadProperties()`, `selectProperty()`, `randomGuestName()` — CSV parsing + interactive picker |
| `scripts/lib/reservation-api.js` | `getReservations()`, `createReservation()` — reservation fetch/create via Chrome |

All modules are zero-dependency (Node.js built-ins only).
