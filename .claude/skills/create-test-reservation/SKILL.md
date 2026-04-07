---
name: create-test-reservation
description: Create a test reservation on Cloudbeds staging using Chrome browser automation. Generates a random guest name, fills in all fields, and confirms the reservation.
tools:
  - mcp__claude-in-chrome__tabs_context_mcp
  - mcp__claude-in-chrome__tabs_create_mcp
  - mcp__claude-in-chrome__navigate
  - mcp__claude-in-chrome__computer
  - mcp__claude-in-chrome__read_page
  - mcp__claude-in-chrome__form_input
  - Read
  - Bash
---

# Create Test Reservation

Automate creation of a test reservation on Cloudbeds staging via Chrome browser automation.

## Prerequisites

- Chrome must be open with the Claude in Chrome extension active
- You must be logged in to Cloudbeds staging (us2.cloudbeds-stage.com)
- The property must have rooms available for the selected dates

## Guest Name Generation

Read the guest name list from `tests/example-names.md` in the workspace root. Each line contains "FirstName LastName". Pick a random line using:

```bash
shuf -n 1 tests/example-names.md
```

Split the result into first name and last name.

## Flow

### Step 1: Find or create a tab on staging

1. Call `tabs_context_mcp` to check existing tabs
2. Look for a tab already on `us2.cloudbeds-stage.com`
3. If none found, create a new tab and navigate to the staging URL
4. If a tab is on the login page, stop and ask the user to log in first

### Step 2: Navigate to New Reservation

Navigate to: `https://us2.cloudbeds-stage.com/connect/20714336047283#/reservations/create`

Wait 2 seconds for the page to load.

### Step 3: Step 1 — Availability

1. **Select Source**: Click the source dropdown (combobox "None Selected"), select "Walk-In"
2. **Set Check-In date**: Set to tomorrow's date in MM/DD/YYYY format
3. **Set Check-Out date**: Set to 2 days after check-in in MM/DD/YYYY format
4. **Click SEARCH**: Click the search button and wait 2 seconds
5. **Add a room**: Click the first "ADD" button to add the first available room type
6. **Proceed**: Wait 2 seconds, then click the "BOOKING DETAILS >" button at bottom right

### Step 4: Step 2 — Details

1. Close any info tooltip/popup that appears (click the X)
2. Read the form fields
3. Fill in:
   - **First Name**: The random first name from the generated guest name
   - **Last Name**: The random last name from the generated guest name
   - **Email**: `{firstname}.{lastname}@test-cloudbeds.com` (lowercase, no spaces)
4. Click "CONFIRM & PAY >" button at bottom right

### Step 5: Step 5 — Payment

1. Scroll down to see the Payment Information section on the right
2. Fill in:
   - **Name of Cardholder**: "{FirstName} {LastName}" (the same random name)
   - **Card Number**: Click on the card number field and type `4242424242424242` (Stripe test card)
   - **Expiration**: Click on the expiration field and type `10/30`
   - **CVV**: Click on the CVV field and type `123`
3. Click "Confirm reservation (Record existing payment)" button at bottom right
4. A "PROCESS PAYMENT" dialog appears — click "PROCESS PAYMENT"
5. Wait 5 seconds for the reservation to be created

### Step 6: Verify

Take a screenshot to confirm the reservation was created. The page should show:
- The guest name at the top
- A reservation ID
- Status "CONFIRMED" (green badge)
- The accommodation details

Report the reservation ID and guest name to the user.

## Important Notes

- The card number 4242424242424242 is the Stripe test card — it works on staging but never on production
- Always use Walk-In as the source for test reservations
- Date fields use MM/DD/YYYY format
- The Stripe card fields may be in an iframe — use coordinate-based clicking if form_input doesn't work
- If any step fails, take a screenshot and report what went wrong
- The property ID (20714336047283) is for "Taco House Mexico CBPay-Stripe us2-stage" — this may need to change for different staging properties