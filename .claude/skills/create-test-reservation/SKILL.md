---
name: create-test-reservation
description: Create a test reservation on Cloudbeds staging. Runs a property selector script, then automates Chrome via PinchTab to fill the reservation form.
tools:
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

## Step 3: Navigate to the reservation page

Use PinchTab to open and interact with the page. PinchTab reuses an existing
Chrome profile so staging auth is already available.

```bash
pinchtab nav "$RESERVATION_URL"
pinchtab wait --text "New Reservation" --timeout 10000
pinchtab snap --interactive --max-tokens 2000
```

If the page shows a login form instead of "New Reservation", STOP and tell the
user to log in first (open Chrome manually, log in, then retry).

## Step 4: Availability (Wizard Step 1)

Execute these in order. Use `pinchtab snap --interactive` between steps only
when you need to discover element refs.

```bash
# Find and click the source combobox ("NONE SELECTED")
pinchtab snap --interactive --max-tokens 1500
pinchtab click "NONE SELECTED"
pinchtab wait --timeout 1000
pinchtab click "Walk-In"

# Fill dates
pinchtab find "Check-in"
pinchtab click "Check-in"
pinchtab keyboard --selectall
pinchtab keyboard --type "$CHECKIN"
pinchtab press Tab
pinchtab keyboard --selectall
pinchtab keyboard --type "$CHECKOUT"

# Search availability
pinchtab click "SEARCH"
pinchtab wait --timeout 5000 --text "Add"

# Add first available room
pinchtab snap --interactive --max-tokens 1500
pinchtab click "Add"        # first Add button
pinchtab wait --timeout 3000
pinchtab click "BOOKING DETAILS"
pinchtab wait --timeout 3000
```

## Step 5: Details (Wizard Step 2)

```bash
pinchtab snap --interactive --max-tokens 1500

# Close any tooltip popup if present
pinchtab eval 'document.querySelector("[class*=tooltip] button, [class*=popover] button")?.click()'

# Fill guest details
pinchtab fill "First Name" "$GUEST_FIRST"
pinchtab fill "Last Name" "$GUEST_LAST"
pinchtab fill "Email" "$GUEST_EMAIL"

pinchtab click "CONFIRM & PAY"
pinchtab wait --timeout 3000
```

## Step 6: Payment (Wizard Step 5)

```bash
pinchtab scroll --direction down --amount 300
pinchtab snap --interactive --max-tokens 2000

# Cardholder name
pinchtab fill "Cardholder" "$GUEST_FIRST $GUEST_LAST"

# Stripe iframe fields — use frame scoping
pinchtab frame --name "stripe"   # or locate the iframe
pinchtab fill "Card number" "4242424242424242"
pinchtab fill "Expiration" "10/30"
pinchtab fill "CVC" "123"
pinchtab frame --top              # back to main frame

pinchtab click "Confirm reservation"
pinchtab wait --timeout 5000 --text "PROCESS PAYMENT"
pinchtab click "PROCESS PAYMENT"
pinchtab wait --timeout 8000
```

## Step 7: Verify and report

```bash
pinchtab snap --max-tokens 2000
pinchtab text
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
- Stripe card fields are in an iframe — use `pinchtab frame` to scope into it before filling, then `pinchtab frame --top` to return
- The "BOOKING DETAILS >" and "CONFIRM & PAY >" buttons are at the bottom-right of the viewport
- The "Confirm reservation" button has a dropdown arrow next to it — click the main button text, not the arrow
