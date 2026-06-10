# Prompt: Improve UI/Browser/E2E Testing Capabilities

## Date
2026-06-10

## Original Prompt

In this workspace, Claude (including the MCPs) is currently really awful at doing UI/in-browser/E2E testing. More specifically, it's not good at:
- knowing when to use Claude in Chrome
  - relatedly: considering other browser automation / interaction tools
- knowing what browser extensions are activated
  - knowing what each essential internally created browser extension does [MFD Frontend Utility, Booking Engine Dev Tools]
  - understanding and knowing how to use the "Allow CORS" extension
- loading the necessary URLs to test
- finding good test properties for various purposes
- finding good test reservations within test properties
- finding the correct page within MFD to test a ticket
- finding and loading the correct application to test in
- prompting user to visually inspect a page it opened
- knowing when MFD has actually loaded - it often thinks it successfully loaded when it's actually:
  - showing a screen-covering error message;
  - continuing to display the loading bar; or
  - [on occasion] just showing a blank page
- creating PBL (pay by link) pages
- loading PBL (pay by link) pages
- writing E2E or in-browser/UI tests
- manually doing E2E tests itself using Claude in Chrome
- logging into cloudbeds or cloudbeds-stage, even with the necessary info to do so provided in a .env file
- writing scripts to automate parts of the above (or all of the above)
- finding and storing selectors to use for particular buttons
- updating its model of the various applications when they change

Make a comprehensive document that outlines all of the needed areas of improvement, and create an extensive plan to address them. Stop to ask me questions whenever needed - don't make major assumptions. Also looks for anything I might have missed as potential areas where major improvement is needed, and ask me about them.

Trend towards using "hard" (non-Claude) automation wherever it's possible (things like Playwright, Cypress, etc; and when available, existing tools for creating mocks - especially within MFD), instead of relying solely on running automations within Claude Code.

The end goal is to be able to point Claude Code (in this directory) at a Jira ticket, and have it properly test it, including loading the correct page to manually inspect it. Bonus points if it also prompts the user when the page is loaded in Chrome, and when the user confirms they're looking at it, performs the necessary steps to perform the ticket.

## Goal

Be able to point Claude Code at a Jira ticket and have it:
1. Properly test the ticket
2. Load the correct page to manually inspect
3. Prompt the user when the page is loaded
4. On user confirmation, perform the necessary steps to execute the ticket

## Constraints
- Prefer "hard" automation (Playwright, Cypress, existing mock tools) over Claude-in-Chrome
- Use existing MFD tools where available
