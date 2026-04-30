---
name: create-test-reservation
description: Create a test reservation on Cloudbeds staging. Runs a property selector script, then automates Chrome to fill the reservation form.
tools:
  - mcp__claude-in-chrome__tabs_context_mcp
  - mcp__claude-in-chrome__tabs_create_mcp
  - mcp__claude-in-chrome__navigate
  - mcp__claude-in-chrome__computer
  - mcp__claude-in-chrome__read_page
  - mcp__claude-in-chrome__form_input
  - Bash
---

# Create Test Reservation

## Step 1: Run the property selector script

Run the script and capture its output. Pass any user-provided arguments through.

```bash
bash scripts/staging/select-hotel.sh [ARGUMENTS]
```

Arguments the user may provide:
- A hotel name or search term → pass as `--query "<term>"`
- "random" → pass as `--random`
- A number → pass as `--index <n>`
- Nothing → run interactively (the script will prompt)

Parse the stdout key=value pairs into variables. The critical ones are:
- `RESERVATION_URL` — the URL to navigate to
- `GUEST_FIRST` — first name for the guest
- `GUEST_LAST` — last name for the guest
- `GUEST_EMAIL` — email address
- `HOTEL_NAME` — for reporting back to the user

## Step 2: Compute dates

```bash
# Tomorrow as check-in (macOS date syntax)
CHECKIN=$(date -v+1d '+%m/%d/%Y')
# Day after tomorrow as check-out
CHECKOUT=$(date -v+3d '+%m/%d/%Y')
```

## Step 3: Open Chrome tab

1. `tabs_context_mcp` — check existing tabs
2. If a tab is on the same domain as RESERVATION_URL, reuse it. Otherwise `tabs_create_mcp`.
3. If any matching tab is on a login page (`/auth/login` or `auth.cloudbeds-stage.com/login`), STOP and tell the user to log in first.

## Step 4: Navigate and wait

```
navigate(url=RESERVATION_URL, tabId=TAB)
wait(2 seconds)
screenshot → verify "New Reservation" heading visible
```

## Step 5: Availability (Wizard Step 1)

Execute these in order. After each action, do NOT screenshot unless something fails.

```
read_page(filter=interactive) → find source combobox, date fields, search button

1. Click the source combobox (the one showing "NONE SELECTED")
2. wait(1 second)
3. screenshot → find "Walk-In" in the dropdown
4. Click "Walk-In"
5. Triple-click the check-in date field → type CHECKIN
6. key(Tab)
7. Triple-click the check-out date field → type CHECKOUT
8. Click the SEARCH button
9. wait(2 seconds)
10. screenshot → verify availability table appeared
11. read_page(filter=interactive) → find the first "Add" button
12. Click the first "Add" button
13. wait(2 seconds)
14. Click "BOOKING DETAILS >" button (bottom-right of page)
15. wait(2 seconds)
```

## Step 6: Details (Wizard Step 2)

```
1. screenshot → check for info tooltip popup
2. If tooltip/popup visible, click its X to close it
3. read_page(filter=interactive) → find First Name, Last Name, Email fields
4. form_input(ref=firstName, value=GUEST_FIRST)
5. form_input(ref=lastName, value=GUEST_LAST)
6. form_input(ref=email, value=GUEST_EMAIL)
7. Click "CONFIRM & PAY >" button (bottom-right)
8. wait(2 seconds)
```

## Step 7: Payment (Wizard Step 5)

```
1. scroll down on the right side to see Payment Information
2. read_page(filter=interactive) → find cardholder name field
3. form_input(ref=cardholderName, value="GUEST_FIRST GUEST_LAST")
4. Click the Card Number input field BY COORDINATES (it's a Stripe iframe)
5. type("4242424242424242")
6. Click the Expiration field BY COORDINATES
7. type("10/30")
8. Click the CVV field BY COORDINATES
9. type("123")
10. Click "Confirm reservation (Record existing payment)" button
11. wait(3 seconds)
12. screenshot → check for "PROCESS PAYMENT" dialog
13. Click "PROCESS PAYMENT" button in the dialog
14. wait(5 seconds)
```

## Step 8: Verify and report

```
screenshot → verify reservation was created
```

The page should now show the reservation detail view with:
- Guest name at the top
- Reservation ID (alphanumeric code below the name)
- "CONFIRMED" status badge (green)

Report to the user:
```
Reservation created!
  Hotel: HOTEL_NAME
  Guest: GUEST_FIRST GUEST_LAST (GUEST_EMAIL)
  Reservation ID: [from the page]
  Status: CONFIRMED
```

## Error handling

If any step fails:
1. Take a screenshot
2. Report which step failed and what you see
3. Do NOT retry automatically — ask the user what to do

## Important rules

- **NEVER use this on production properties** — the script already filters to Stage only
- Card number 4242424242424242 is Stripe's test card — safe on staging
- Stripe card fields are in an iframe — always use coordinate-based clicks, not ref-based form_input
- The "BOOKING DETAILS >" and "CONFIRM & PAY >" buttons are at the bottom-right of the viewport
- The "Confirm reservation" button has a dropdown arrow next to it — click the main button text, not the arrow
