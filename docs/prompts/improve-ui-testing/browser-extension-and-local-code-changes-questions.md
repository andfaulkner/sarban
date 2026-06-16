Question 1
==========
Examine this codebase to answer the question: https://github.com/cloudbeds/mfd-frontend-extension. Have a subagent do this and return an answer. Make sure the subagent knows what we care about is testing local changes to MFE repos, on
properties on cloudbeds-stage.com and cloudbeds.com. And note that activating this button so it looks like this is what we care about here: [Image #1]. Activated means "it's on and applying the local changes to the properties on
cloudbeds-stage or cloudbeds (depending on what type of page it's active on). It does this (from what I understand of it) by replacing the .js file(s) loaded from stage with locally loaded .js files, built in the background by the
docker instances. But confirm this by examining the codebase itself. But confirm all this and get the right answer from the repo. DO NOT explain any of the other behaviour the extension does - we JUST care about applying local changes
to MFEs in cloudbeds.com and cloudbeds-stage.com

----

Question 2
==========
Examine this codebase to answer the question more deeply and correctly: http://github.com/cloudbeds/bookingengine-extension. What we care about is this:
"""
Local Asset Interception & Redirect — Uses declarativeNetRequest rules to intercept JS/CSS requests destined for booking-engine.cloudbeds.com (or CDN) and redirect them to localhost:3000. This lets you run npm start in
bookingengine-front and have your local build served on any live Booking Engine instance — including production properties — with full HMR support.
"""
The goal is to apply local changes to beng to a booking engine page on prod or stage.

Any time this is going to be used, run `npm start` in bookingengine-front first (you should probably get a subagent to do this - if that makes sense). If you also modified payment-sdk-workspaces, you should also run ./psw beng in that
repo.

----

Question 3
==========
# Pre-Merge Testing: Running Local Code Against Staging/Prod

Local code changes are tested against remote staging/prod backends by swapping frontend assets in the browser. The user has Chrome extensions that redirect asset requests to locally-served bundles.

## MFD (Myfrontdesk)

The mfd-docker-frontend containers are typically already running (via `mfe start`). Each container watches its sibling `mfd-*` repo and auto-rebuilds on code changes.

To test against staging/prod:
- The user navigates to any MFD environment (stage, prod, devbox) in Chrome
- They open the MFD Frontend Utility Chrome extension → Manifests tab → select "local"
- This sets a `front_url` cookie so the remote shell loads bundles from the local Docker dev servers instead of the CDN
- Code changes in sibling `mfd-*` repos trigger automatic webpack rebuilds and are reflected immediately

The extension also supports Branch overrides (pin individual MFEs to remote branch builds) and LaunchDarkly feature flag overrides.

## Booking Engine

- Run `npm start` in `bookingengine-front` (serves on localhost:3000)
- The user navigates to any live Booking Engine instance (stage or prod)
- They activate the Booking Engine Dev Tools Chrome extension, which redirects all BE JS/CSS requests to localhost:3000

## Payment SDK in Booking Engine

Run `./psw beng` from payment-sdk-workspaces root. This builds and yalc-links local `@cloudbeds/payment-sdk` into a local `bookingengine-front` with file watching. The user then uses the Booking Engine Dev Tools extension to redirect
the browser to that local instance.

## Payment SDK Standalone (Pay By Link)

Run `./psw start` from payment-sdk-workspaces root. Runs PBL locally on localhost:3000. Point at stage via localStorage:

    localStorage.setItem('__api_domain', 'https://hotels.cloudbeds-stage.com');
    localStorage.setItem('__paym_sdk_api_url', 'https://api.cloudbeds-stage.com');
    localStorage.setItem('__paym_sdk_base_url', 'https://hotels.cloudbeds-stage.com');

## Payment Tokenization in MFEs

Run `./psw mfe start` from payment-sdk-workspaces root. Auto-detects which running `mfd-*` Docker containers depend on `@cloudbeds/payment-tokenization` (mfd-folio, mfd-payments, mfd-common), volume-mounts the local build over their
node_modules, and watches for changes. The user then uses the MFD Frontend Utility extension as described in the MFD section above.

Other subcommands: `./psw mfe stop` (removes overlay), `./psw mfe status` (shows state).
