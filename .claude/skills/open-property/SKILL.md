---
name: open-property
description: Log into Cloudbeds (stage or prod) and open a property dashboard in Chrome. Used as a precursor to test flows.
tools:
  - mcp__claude-in-chrome__tabs_context_mcp
  - mcp__claude-in-chrome__tabs_create_mcp
  - mcp__claude-in-chrome__navigate
  - mcp__claude-in-chrome__read_page
  - mcp__claude-in-chrome__form_input
  - mcp__claude-in-chrome__computer
  - mcp__claude-in-chrome__javascript_tool
  - Bash
  - AskUserQuestion
argument-hint: "<PropertyId> [stage|prod]  (e.g. 176970, 335459 prod, 3325886182199318)"
---

# Open Property

Opens a Cloudbeds property in Chrome, handling login if the session has expired.

## Arguments

- `<PropertyId> [env]` — property ID + optional environment (`stage` or `prod`, default: `stage`)
- Examples: `176970`, `335459 prod`, `3325886182199318`
- If no argument given, show the property list and ask the user to choose

## Property list location

`tests/mock-data/example-hotels.csv` — the canonical property database.

## Step 1: Resolve property

Parse the user's argument to extract `PROPERTY_ID` and `ENV` (default `stage`).

### If a PropertyId was provided:

```bash
bash .claude/skills/open-property/open-property.sh <PropertyId> <env>
```

If the script exits with code 2, it means the property exists in a different environment. Report the suggestion to the user (e.g. "Property 529 exists in Prod, not Stage. Run with: `529 prod`") and ask what to do.

Parse the key=value output. The critical values:
- `PROPERTY_NAME`, `PROPERTY_ENV`, `PROPERTY_MODE`
- `DASHBOARD_URL` — the URL to navigate to
- `PROPERTY_GATEWAY`, `PROPERTY_COUNTRY`, `PROPERTY_REGION` — for reporting

### If NO PropertyId was provided:

```bash
bash .claude/skills/open-property/open-property.sh --list all
```

Show the output table to the user and ask them to provide a PropertyId and environment. Tell them: "Provide a PropertyId, optionally followed by `prod` (defaults to stage). Example: `335459` or `529 prod`"

Then re-run:

```bash
bash .claude/skills/open-property/open-property.sh <chosen_id> <chosen_env>
```

### Prod safety check

If `PROPERTY_ENV` is `Prod` and `PROPERTY_MODE` is `Live`, warn the user:

```
WARNING: This is a LIVE PRODUCTION property with real payments. Proceed? (yes/no)
```

Do NOT proceed without explicit confirmation.

## Step 2: Open Chrome tab

1. `tabs_context_mcp` — get current tabs
2. Match domain based on environment:
   - Stage US1: `hotels.cloudbeds-stage.com`
   - Stage US2: `us2.cloudbeds-stage.com`
   - Prod US1: `hotels.cloudbeds.com`
   - Prod US2: `us2.cloudbeds.com`
3. Find an existing tab on the matching domain. If found, reuse it. Otherwise `tabs_create_mcp`.

Store the `tabId` for all subsequent steps.

## Step 3: Navigate to the property

```
navigate(url=DASHBOARD_URL, tabId=TAB)
```

Wait 3 seconds, then take a screenshot to check the page state.

## Step 4: Handle page state

Check the screenshot and URL. There are three possible states:

### State A: Dashboard loaded (no login needed)

The page shows the property dashboard (sidebar nav, reservation stats, property name in header). **Done — skip to Step 6.**

### State B: Login page (`auth.cloudbeds-stage.com`, `auth.cloudbeds.com`, or path contains `/auth/login`)

The session expired. Proceed to Step 5 (Login flow).

### State C: Property switcher or different property

You landed on a different property or the property selector. After login completes, re-navigate to `DASHBOARD_URL`.

## Step 5: Login flow

### 5a: Detect login page type

Read the page:
```
read_page(tabId=TAB, filter=interactive)
```

Look for these elements:
- **Email/username input** — typically ref for an input with placeholder "Email" or label "Email"
- **Password input** — typically ref for a password-type input
- **"Sign In" or "Log In" button**
- **SSO / "Sign in with Google" button** — if present, offer it as an option

### 5b: Ask for credentials (first time only)

Use AskUserQuestion:
```
I need to log into [domain]. How would you like to authenticate?

1. **Email + password** — I'll fill in the form (provide email and password)
2. **SSO / Google** — I'll click the SSO button, you complete the popup
3. **Manual** — you log in yourself, then tell me when done

Which approach, and credentials if option 1?
```

### 5c: Email + Password login

```
1. form_input(ref=<email_ref>, value=<email>)
2. form_input(ref=<password_ref>, value=<password>)
3. Click the "Sign In" / "Log In" button
4. Wait 5 seconds
5. Screenshot — check result
```

If there's a 2FA/MFA prompt, tell the user and wait for them to complete it.

### 5d: SSO login

```
1. Click the SSO / Google sign-in button
2. Tell the user: "SSO popup should appear — please complete authentication there."
3. Wait for user confirmation
4. Screenshot — verify login succeeded
```

### 5e: Verify login succeeded

After login attempt, check:
- URL no longer contains `/auth/login`
- Page shows MFD content (sidebar nav, dashboard, or property selector)

If login failed (still on login page, error message visible), report the error and ask the user what to do. Do NOT retry automatically.

## Step 6: Verify property dashboard

After login (or if already logged in), confirm:

1. Screenshot the page
2. The page should show the property dashboard with:
   - Property name visible in the header or sidebar
   - Navigation sidebar (Reservations, Housekeeping, etc.)
   - Dashboard content area

If on the wrong property or property selector, navigate to `DASHBOARD_URL` again.

## Step 7: Report

Tell the user:

```
Property ready! [ENV]
  Property: PROPERTY_NAME
  ID: PROPERTY_ID
  Gateway: PROPERTY_GATEWAY (PROPERTY_COUNTRY)
  Region: PROPERTY_REGION
  Mode: PROPERTY_MODE
  Tab: [tabId]
```

## Error handling

If any step fails:
1. Take a screenshot
2. Report which step failed and what you see on screen
3. Do NOT retry automatically — ask the user what to do

## Important rules

- **Prod Live properties require explicit confirmation** before proceeding
- **Do not store credentials** — ask each session if needed
- **If login page has CAPTCHA**, stop and tell the user to complete it manually
- **If MFA/2FA prompt appears**, stop and tell the user to complete it
- The `tabId` from step 2 must be used for ALL subsequent Chrome tool calls
