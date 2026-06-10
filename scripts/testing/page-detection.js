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
   * MFD page state detection — compact for AppleScript length limits.
   * Checks: auth redirect, service-down, error modals, progressbar, nav/content.
   * No single quotes — they break AppleScript shell escaping.
   */
  mfd: `(function(){var r={state:"BLANK",details:{}};var l=window.location.href;r.details.url=l;if(l.indexOf("signin.cloudbeds")!==-1||l.indexOf("auth.cloudbeds")!==-1||l.indexOf("/auth/login")!==-1||l.indexOf("/authorize")!==-1){r.state="AUTH_REQUIRED";return JSON.stringify(r)}var sd=document.querySelector("div[style*=\\"999999999\\"]");if(sd){r.state="ERROR";r.details.error="service_down";return JSON.stringify(r)}var em=document.querySelector("[role=alertdialog]");if(em&&em.textContent&&em.textContent.indexOf("error")!==-1){r.state="ERROR";r.details.error="error_modal";return JSON.stringify(r)}var ce=document.querySelector("[class*=error]");if(ce&&ce.textContent&&ce.textContent.indexOf("Compiled with problems")!==-1){r.state="ERROR";r.details.error="compile_error";return JSON.stringify(r)}if(document.querySelector("[role=progressbar]")){r.state="LOADING";return JSON.stringify(r)}var hn=!!document.querySelector("nav.navbar-desktop,nav[class*=navbar],[data-testid=sidebar]");var tl=document.title&&document.title!=="Loading ..."&&document.title!=="Loading..."&&document.title.indexOf("myfrontdesk")===-1;var hr=!!document.querySelector("#root");var hc=hr&&document.querySelector("#root").children.length>0;if(hn||(hc&&tl)){r.state="LOADED";r.details.title=document.title;r.details.hash=window.location.hash;r.details.hasNav=hn;return JSON.stringify(r)}var bs=document.body?document.body.innerHTML.length:0;if(bs>50000&&tl){r.state="LOADED";r.details.title=document.title;r.details.hash=window.location.hash;r.details.heuristic=true;return JSON.stringify(r)}r.state="BLANK";r.details.bodyLength=bs;r.details.title=document.title;return JSON.stringify(r)})()`,

  /**
   * Booking Engine page state detection — compact for AppleScript length limits.
   */
  bookingEngine: `(function(){var r={state:"BLANK",details:{}};r.details.url=window.location.href;var he=false;if(window.__beErrors&&window.__beErrors.length>0)he=true;var ce=document.querySelectorAll("[class*=error],[class*=Error]");if(ce.length>0){var et="";ce.forEach(function(e){et+=e.textContent+" "});if(et.indexOf("error")!==-1||et.indexOf("Error")!==-1)he=true}if(he){r.state="ERROR";r.details.error="js_error";return JSON.stringify(r)}var dp=document.querySelector("[class*=date-picker],[class*=datepicker],[data-testid*=date],input[type=date],[class*=DatePicker]");var rs=document.querySelector("[class*=room-select],[class*=room-type],[data-testid*=room],[class*=RoomType]");var bw=document.querySelector("[id*=booking],[class*=booking-widget],[class*=BookingWidget],#hbe-widget");if((dp||rs)&&bw){r.state="LOADED";r.details.hasDatePicker=!!dp;r.details.hasRoomSelector=!!rs;return JSON.stringify(r)}var sk=document.querySelector("[class*=skeleton],[class*=spinner],[class*=loading],[role=progressbar]");if(sk||bw){r.state="LOADING";return JSON.stringify(r)}r.details.bodyLength=document.body?document.body.innerHTML.length:0;return JSON.stringify(r)})()`,

  /**
   * PBL (Pay By Link) page state detection — compact for AppleScript length limits.
   */
  pbl: `(function(){var r={state:"BLANK",details:{}};r.details.url=window.location.href;var ee=document.querySelector("[class*=error-message],[class*=ErrorMessage],[data-testid*=error]");if(ee&&ee.textContent){r.state="ERROR";r.details.error="payment_error";r.details.text=ee.textContent.substring(0,200);return JSON.stringify(r)}var bt=document.body?document.body.textContent:"";if(bt.indexOf("expired")!==-1||bt.indexOf("invalid")!==-1||bt.indexOf("not found")!==-1){r.state="ERROR";r.details.error="link_invalid";return JSON.stringify(r)}var si=document.querySelector("iframe[src*=\\"stripe.com\\"],iframe[name*=\\"__privateStripeFrame\\"]");var pf=document.querySelector("[class*=payment-form],[class*=PaymentForm],[data-testid*=payment],form");if(si&&pf){r.state="LOADED";r.details.hasStripeIframe=true;r.details.hasPaymentForm=true;return JSON.stringify(r)}var sp=document.querySelector("[class*=spinner],[class*=loading],[role=progressbar]");if(sp||pf){r.state="LOADING";r.details.hasPaymentForm=!!pf;r.details.hasStripeIframe=!!si;return JSON.stringify(r)}r.details.bodyLength=document.body?document.body.innerHTML.length:0;return JSON.stringify(r)})()`,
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
