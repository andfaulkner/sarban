#!/usr/bin/env node
/**
 * Page load detection library for MFD, Booking Engine, and PBL.
 *
 * Returns one of: LOADING, LOADED, ERROR, AUTH_REQUIRED, BLANK
 *
 * Two usage modes:
 *   1. Node.js — import and call detect*() which run JS via chrome-api.js
 *   2. Standalone JS — import the snippet builders and run them directly
 *      in Claude-in-Chrome's javascript_tool
 */

import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { runJsInChrome, runJsInActiveTab, sleep } from "../staging/shared/chrome-api.js";

const __dirname = dirname(fileURLToPath(import.meta.url));

// ── Detection states ────────────────────────────────────────────────────

export const PageState = Object.freeze({
  LOADING: "LOADING",
  LOADED: "LOADED",
  ERROR: "ERROR",
  AUTH_REQUIRED: "AUTH_REQUIRED",
  BLANK: "BLANK",
});

// ── Standalone JS snippets (for Claude-in-Chrome javascript_tool) ───────
// Each returns a JSON string: { state, details }

export const snippets = {
  /**
   * MFD page state detection.
   * Checks progressbar, mfdCommon, error modals, service-down page, auth redirect.
   */
  mfd: `(function() {
    var result = { state: "BLANK", details: {} };
    var loc = window.location.href;
    result.details.url = loc;

    // AUTH_REQUIRED: redirected to signin/auth
    if (loc.indexOf("signin.cloudbeds") !== -1 ||
        loc.indexOf("auth.cloudbeds") !== -1 ||
        loc.indexOf("/auth/login") !== -1 ||
        loc.indexOf("/authorize") !== -1) {
      result.state = "AUTH_REQUIRED";
      return JSON.stringify(result);
    }

    // ERROR: Service Down page (z-index 999999999 overlay with "System Maintenance")
    var serviceDown = document.querySelector('div[style*="999999999"]');
    if (serviceDown) {
      result.state = "ERROR";
      result.details.error = "service_down";
      result.details.text = serviceDown.textContent.substring(0, 200);
      return JSON.stringify(result);
    }

    // ERROR: ErrorConfirmationModal (ui-library ConfirmationModal with error content)
    var errorModal = document.querySelector('[class*="ConfirmationModal"], [role="alertdialog"]');
    if (errorModal && errorModal.textContent && errorModal.textContent.indexOf("error") !== -1) {
      result.state = "ERROR";
      result.details.error = "error_modal";
      result.details.text = errorModal.textContent.substring(0, 200);
      return JSON.stringify(result);
    }

    // ERROR: Webpack/rspack compile error overlay
    var compileError = document.querySelector('[class*="error"]');
    if (compileError && compileError.textContent && compileError.textContent.indexOf("Compiled with problems") !== -1) {
      result.state = "ERROR";
      result.details.error = "compile_error";
      return JSON.stringify(result);
    }

    // LOADING: PageLoader progressbar is present
    var progressbar = document.querySelector('[role="progressbar"]');
    if (progressbar) {
      result.state = "LOADING";
      return JSON.stringify(result);
    }

    // LOADED: progressbar gone + app bootstrapped
    var hasMfdCommon = typeof window.mfdCommon !== "undefined" || !!document.querySelector('[data-testid="sidebar"], nav[class*="Nav"], #sidebar');
    var hasContent = !!document.querySelector('[data-testid="sidebar"], nav[class*="Nav"], #sidebar, [class*="sidebar"], [class*="dashboard"], [class*="reservations"]');

    if (hasMfdCommon || hasContent) {
      result.state = "LOADED";
      result.details.title = document.title;
      result.details.hash = window.location.hash;
      return JSON.stringify(result);
    }

    // BLANK: nothing rendered
    result.state = "BLANK";
    result.details.bodyLength = document.body ? document.body.innerHTML.length : 0;
    result.details.title = document.title;
    return JSON.stringify(result);
  })()`,

  /**
   * Booking Engine page state detection.
   * Checks for booking widget, date picker, room selector, error states.
   */
  bookingEngine: `(function() {
    var result = { state: "BLANK", details: {} };
    var loc = window.location.href;
    result.details.url = loc;

    // ERROR: JS errors or blank widget area
    var hasErrors = false;
    if (window.__beErrors && window.__beErrors.length > 0) {
      hasErrors = true;
    }
    var consoleErrors = document.querySelectorAll('[class*="error"], [class*="Error"]');
    if (consoleErrors.length > 0) {
      var errorText = "";
      consoleErrors.forEach(function(el) { errorText += el.textContent + " "; });
      if (errorText.indexOf("error") !== -1 || errorText.indexOf("Error") !== -1) {
        hasErrors = true;
      }
    }
    if (hasErrors) {
      result.state = "ERROR";
      result.details.error = "js_error";
      return JSON.stringify(result);
    }

    // LOADED: booking widget interactive (date picker or room selector visible)
    var datePicker = document.querySelector('[class*="date-picker"], [class*="datepicker"], [data-testid*="date"], input[type="date"], [class*="DatePicker"]');
    var roomSelector = document.querySelector('[class*="room-select"], [class*="room-type"], [data-testid*="room"], [class*="RoomType"]');
    var bookingWidget = document.querySelector('[id*="booking"], [class*="booking-widget"], [class*="BookingWidget"], #hbe-widget');

    if ((datePicker || roomSelector) && bookingWidget) {
      result.state = "LOADED";
      result.details.hasDatePicker = !!datePicker;
      result.details.hasRoomSelector = !!roomSelector;
      return JSON.stringify(result);
    }

    // LOADING: widget skeleton/spinner visible
    var skeleton = document.querySelector('[class*="skeleton"], [class*="spinner"], [class*="loading"], [role="progressbar"]');
    if (skeleton || bookingWidget) {
      result.state = "LOADING";
      return JSON.stringify(result);
    }

    // BLANK
    result.state = "BLANK";
    result.details.bodyLength = document.body ? document.body.innerHTML.length : 0;
    return JSON.stringify(result);
  })()`,

  /**
   * PBL (Pay By Link) page state detection.
   * Checks for payment form, Stripe iframe, error messages, token auth.
   */
  pbl: `(function() {
    var result = { state: "BLANK", details: {} };
    var loc = window.location.href;
    result.details.url = loc;

    // ERROR: error message visible or Stripe not loaded when expected
    var errorEl = document.querySelector('[class*="error-message"], [class*="ErrorMessage"], [data-testid*="error"]');
    if (errorEl && errorEl.textContent) {
      result.state = "ERROR";
      result.details.error = "payment_error";
      result.details.text = errorEl.textContent.substring(0, 200);
      return JSON.stringify(result);
    }

    // Check for expired/invalid link
    var bodyText = document.body ? document.body.textContent : "";
    if (bodyText.indexOf("expired") !== -1 || bodyText.indexOf("invalid") !== -1 || bodyText.indexOf("not found") !== -1) {
      result.state = "ERROR";
      result.details.error = "link_invalid";
      return JSON.stringify(result);
    }

    // LOADED: payment form rendered with Stripe iframe
    var stripeIframe = document.querySelector('iframe[src*="stripe.com"], iframe[name*="__privateStripeFrame"]');
    var paymentForm = document.querySelector('[class*="payment-form"], [class*="PaymentForm"], [data-testid*="payment"], form');

    if (stripeIframe && paymentForm) {
      result.state = "LOADED";
      result.details.hasStripeIframe = true;
      result.details.hasPaymentForm = true;
      return JSON.stringify(result);
    }

    // LOADING: form partially rendered or Stripe loading
    var spinner = document.querySelector('[class*="spinner"], [class*="loading"], [role="progressbar"]');
    if (spinner || paymentForm) {
      result.state = "LOADING";
      result.details.hasPaymentForm = !!paymentForm;
      result.details.hasStripeIframe = !!stripeIframe;
      return JSON.stringify(result);
    }

    // BLANK
    result.state = "BLANK";
    result.details.bodyLength = document.body ? document.body.innerHTML.length : 0;
    return JSON.stringify(result);
  })()`,
};

// ── Node.js detection functions (run via chrome-api.js) ─────────────────

function parseDetectionResult(raw) {
  if (!raw) return { state: PageState.BLANK, details: {} };
  try {
    return JSON.parse(raw);
  } catch {
    return { state: PageState.BLANK, details: { raw } };
  }
}

/**
 * Detect MFD page state via chrome-api (AppleScript/CDP).
 * @param {string} domain - Domain to match in Chrome tabs
 * @param {object} [opts] - { cdpPort, timeoutMs }
 */
export async function detectMfd(domain, opts = {}) {
  const js = `
    window.__cbResult = ${snippets.mfd};
    window.__cbDone = true;
  `.trim();
  const raw = await runJsInChrome(js, domain, opts);
  return parseDetectionResult(raw);
}

/**
 * Detect MFD page state in the currently active Chrome tab (macOS only).
 */
export function detectMfdActiveTab() {
  const raw = runJsInActiveTab(snippets.mfd);
  return parseDetectionResult(raw);
}

/**
 * Detect Booking Engine page state via chrome-api.
 */
export async function detectBookingEngine(domain, opts = {}) {
  const js = `
    window.__cbResult = ${snippets.bookingEngine};
    window.__cbDone = true;
  `.trim();
  const raw = await runJsInChrome(js, domain, opts);
  return parseDetectionResult(raw);
}

/**
 * Detect PBL page state via chrome-api.
 */
export async function detectPbl(domain, opts = {}) {
  const js = `
    window.__cbResult = ${snippets.pbl};
    window.__cbDone = true;
  `.trim();
  const raw = await runJsInChrome(js, domain, opts);
  return parseDetectionResult(raw);
}

/**
 * Poll until MFD reaches a target state or times out.
 * @param {string} domain
 * @param {object} [opts] - { targetState, timeoutMs, intervalMs, cdpPort }
 * @returns {{ state, details, elapsed }}
 */
export async function waitForMfdState(domain, opts = {}) {
  const {
    targetState = PageState.LOADED,
    timeoutMs = 30_000,
    intervalMs = 1_000,
    cdpPort,
  } = opts;
  const maxAttempts = Math.ceil(timeoutMs / intervalMs);
  const start = Date.now();

  for (let i = 0; i < maxAttempts; i++) {
    const result = await detectMfd(domain, { cdpPort });
    if (result.state === targetState || result.state === PageState.ERROR || result.state === PageState.AUTH_REQUIRED) {
      return { ...result, elapsed: Date.now() - start };
    }
    await sleep(intervalMs);
  }

  return { state: PageState.BLANK, details: { timeout: true }, elapsed: Date.now() - start };
}

/**
 * Poll until Booking Engine reaches a target state or times out.
 */
export async function waitForBeState(domain, opts = {}) {
  const {
    targetState = PageState.LOADED,
    timeoutMs = 30_000,
    intervalMs = 1_000,
    cdpPort,
  } = opts;
  const maxAttempts = Math.ceil(timeoutMs / intervalMs);
  const start = Date.now();

  for (let i = 0; i < maxAttempts; i++) {
    const result = await detectBookingEngine(domain, { cdpPort });
    if (result.state === targetState || result.state === PageState.ERROR) {
      return { ...result, elapsed: Date.now() - start };
    }
    await sleep(intervalMs);
  }

  return { state: PageState.BLANK, details: { timeout: true }, elapsed: Date.now() - start };
}

/**
 * Poll until PBL reaches a target state or times out.
 */
export async function waitForPblState(domain, opts = {}) {
  const {
    targetState = PageState.LOADED,
    timeoutMs = 30_000,
    intervalMs = 1_000,
    cdpPort,
  } = opts;
  const maxAttempts = Math.ceil(timeoutMs / intervalMs);
  const start = Date.now();

  for (let i = 0; i < maxAttempts; i++) {
    const result = await detectPbl(domain, { cdpPort });
    if (result.state === targetState || result.state === PageState.ERROR) {
      return { ...result, elapsed: Date.now() - start };
    }
    await sleep(intervalMs);
  }

  return { state: PageState.BLANK, details: { timeout: true }, elapsed: Date.now() - start };
}

// ── CLI entry point ─────────────────────────────────────────────────────

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/page-detection.js")
);

if (isDirectRun) {
  const args = process.argv.slice(2);
  const app = args[0] || "mfd";
  const domain = args[1] || "cloudbeds-stage.com";

  const isTTY = process.stderr.isTTY;
  const DIM = isTTY ? "\x1b[2m" : "";
  const BOLD = isTTY ? "\x1b[1m" : "";
  const GREEN = isTTY ? "\x1b[32m" : "";
  const RED = isTTY ? "\x1b[31m" : "";
  const YELLOW = isTTY ? "\x1b[33m" : "";
  const RESET = isTTY ? "\x1b[0m" : "";

  const stateColors = {
    LOADED: GREEN,
    LOADING: YELLOW,
    ERROR: RED,
    AUTH_REQUIRED: YELLOW,
    BLANK: RED,
  };

  process.stderr.write(`${BOLD}Page Detection${RESET} — ${app} on ${domain}\n\n`);

  try {
    let result;
    switch (app) {
      case "mfd":
        result = await detectMfd(domain);
        break;
      case "be":
      case "booking-engine":
        result = await detectBookingEngine(domain);
        break;
      case "pbl":
        result = await detectPbl(domain);
        break;
      default:
        process.stderr.write(`${RED}Unknown app: ${app}${RESET}\nUsage: page-detection.js [mfd|be|pbl] [domain]\n`);
        process.exit(1);
    }

    const color = stateColors[result.state] || "";
    process.stderr.write(`  State: ${color}${BOLD}${result.state}${RESET}\n`);
    if (result.details) {
      for (const [k, v] of Object.entries(result.details)) {
        process.stderr.write(`  ${DIM}${k}:${RESET} ${v}\n`);
      }
    }

    process.stdout.write(JSON.stringify(result, null, 2) + "\n");
  } catch (e) {
    process.stderr.write(`${RED}Error:${RESET} ${e.message}\n`);
    process.stdout.write(JSON.stringify({ state: "ERROR", details: { error: e.message } }, null, 2) + "\n");
    process.exit(1);
  }
}
