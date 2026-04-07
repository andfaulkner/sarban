---
name: create-test-reservation
description: Create a test reservation on Cloudbeds staging using Chrome browser automation. Lets the user pick a property, generates a random guest name, fills in all fields, and confirms the reservation.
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
- You must be logged in to Cloudbeds staging
- The property must have rooms available for the selected dates

## Step 0: Property Selection

Read the property list from `tests/mock-data/example-hotels.csv` in the workspace root.

**Filter to staging only:** Only show properties where `Env` is `Stage`. Never create reservations on `Prod` properties.

**Present a fuzzy-searchable list to the user:**

1. Read the CSV and extract all Stage properties
2. Display them in a numbered list showing: Name, Mode (US1/US2), Gateway, Country
3. Ask the user to type a search term or number to select a property
4. If the user types text, filter the list by fuzzy-matching against the Name, Gateway, and Country columns (case-insensitive substring match)
5. If only one match remains, select it automatically
6. If multiple matches remain, show the filtered list and ask again
7. If the user types a number, select that row directly

Extract the selected property's `URL` to use as the base URL for the reservation flow. The reservation creation URL is: `{property_URL}#/reservations/create`

If the property URL contains a `#` fragment already (e.g., `#/dashboard`), strip it before appending `#/reservations/create`.

## Step 1: Guest Name Generation

Read the guest name list from `tests/mock-data/example-names.txt` in the workspace root. Each line contains "FirstName LastName". Pick a random line using:

```bash
shuf -n 1 tests/mock-data/example-names.txt
```

Split the result into first name and last name.

## Step 2: Find or create a Chrome tab

1. Call `tabs_context_mcp` to check existing tabs
2. Look for a tab already on the selected property's domain (cloudbeds-stage.com)
3. If none found, create a new tab
4. If a tab is on the login page (`/auth/login` or `auth.cloudbeds-stage.com/login`), stop and ask the user to log in first

## Step 3: Availability (Wizard Step 1)

Navigate to the reservation creation URL from Step 0.

Wait 2 seconds for the page to load, then:

1. **Select Source**: Click the source dropdown (combobox "None Selected"), select "Walk-In"
2. **Set Check-In date**: Set to tomorrow's date in MM/DD/YYYY format. Triple-click the field to select all, then type the new date.
3. **Set Check-Out date**: Set to 2 days after check-in in MM/DD/YYYY format. Triple-click to select all, then type.
4. **Click SEARCH**: Click the search button and wait 2 seconds for results
5. **Add a room**: Click the first "ADD" button to add the first available room type
6. **Proceed**: Wait 2 seconds, then click the "BOOKING DETAILS >" button at bottom right

## Step 4: Details (Wizard Step 2)

1. Close any info tooltip/popup that appears (click the X)
2. Read the form fields with `read_page` (filter: interactive)
3. Fill in using `form_input`:
   - **First Name**: The random first name
   - **Last Name**: The random last name
   - **Email**: `{firstname}.{lastname}@test-cloudbeds.com` (lowercase, no spaces)
4. Click "CONFIRM & PAY >" button at bottom right

## Step 5: Payment (Wizard Step 5)

1. Scroll down on the right panel to see the Payment Information section
2. Fill in:
   - **Name of Cardholder**: Use `form_input` on the cardholder name field: "{FirstName} {LastName}"
   - **Card Number**: Click on the card number input field by coordinates and type `4242424242424242` (Stripe test card)
   - **Expiration**: Click on the expiration field by coordinates and type `10/30`
   - **CVV**: Click on the CVV field by coordinates and type `123`
3. Click "Confirm reservation (Record existing payment)" button at bottom right
4. A "PROCESS PAYMENT" dialog appears — click "PROCESS PAYMENT"
5. Wait 5 seconds for the reservation to be created

## Step 6: Verify

Take a screenshot to confirm the reservation was created. The page should show:
- The guest name at the top
- A reservation ID
- Status "CONFIRMED" (green badge)
- The accommodation details

Report the reservation ID, guest name, and property name to the user.

## Important Notes

- The card number 4242424242424242 is the Stripe test card — it works on staging but never on production
- **NEVER create reservations on Prod properties** — always filter to Stage only
- Always use Walk-In as the source for test reservations
- Date fields use MM/DD/YYYY format
- The Stripe card fields are rendered by Stripe Elements and may be in an iframe — use coordinate-based clicking with `computer` tool, not `form_input`
- If any step fails, take a screenshot and report what went wrong
- After the reservation is created, the URL will contain the new reservation ID
