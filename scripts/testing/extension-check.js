#!/usr/bin/env node
/**
 * Chrome extension state verification for MFD Frontend Utility and BE Dev Tools.
 *
 * MFD Frontend Utility: checks for `front_url` cookie on the current domain.
 * BE Dev Tools: checks if localhost:3000 is responding and if page scripts
 *   reference localhost sources.
 *
 * Usage:
 *   node scripts/testing/extension-check.js mfd [domain]
 *   node scripts/testing/extension-check.js be
 *   node scripts/testing/extension-check.js all [domain]
 */

import { get } from "node:http";
import { fileURLToPath } from "node:url";
import { runJsInChrome, runJsInActiveTab } from "../staging/shared/chrome-api.js";

// ── Standalone JS snippets (for Claude-in-Chrome) ───────────────────────

export const extensionSnippets = {
  /**
   * Check MFD Frontend Utility — looks for `front_url` cookie.
   * Returns JSON: { active, frontUrl, allCookies }
   */
  mfdFrontendUtility: `(function() {
    var cookies = document.cookie;
    var match = cookies.match(/front_url=([^;]+)/);
    var frontUrl = match ? decodeURIComponent(match[1]) : null;
    return JSON.stringify({
      active: !!frontUrl,
      frontUrl: frontUrl,
      hint: frontUrl
        ? "MFD Frontend Utility is active — loading app.js from " + frontUrl
        : "MFD Frontend Utility is NOT active — no front_url cookie found. Activate the extension in Chrome."
    });
  })()`,

  /**
   * Check if page scripts reference localhost (indicating BE Dev Tools redirect).
   * Returns JSON: { active, localScripts }
   */
  beDevToolsPage: `(function() {
    var scripts = Array.from(document.querySelectorAll("script[src]"));
    var localScripts = scripts
      .map(function(s) { return s.src; })
      .filter(function(src) { return src.indexOf("localhost:3000") !== -1; });
    return JSON.stringify({
      active: localScripts.length > 0,
      localScripts: localScripts,
      hint: localScripts.length > 0
        ? "BE Dev Tools redirect is active — " + localScripts.length + " script(s) loaded from localhost:3000"
        : "BE Dev Tools redirect is NOT active on this page."
    });
  })()`,
};

// ── Node.js check functions ─────────────────────────────────────────────

function parseResult(raw) {
  if (!raw) return { active: false, hint: "No result from browser" };
  try {
    return JSON.parse(raw);
  } catch {
    return { active: false, raw };
  }
}

/**
 * Check MFD Frontend Utility activation via chrome-api.
 * @param {string} domain - Domain to match (e.g., "cloudbeds-stage.com")
 * @param {object} [opts] - { cdpPort }
 */
export async function checkMfdExtension(domain, opts = {}) {
  const js = `
    window.__cbResult = ${extensionSnippets.mfdFrontendUtility};
    window.__cbDone = true;
  `.trim();
  const raw = await runJsInChrome(js, domain, opts);
  return parseResult(raw);
}

/**
 * Check MFD Frontend Utility in the active tab (macOS only).
 */
export function checkMfdExtensionActiveTab() {
  const raw = runJsInActiveTab(extensionSnippets.mfdFrontendUtility);
  return parseResult(raw);
}

/**
 * Check if BE Dev Tools localhost:3000 is responding.
 * @returns {Promise<{ responding: boolean, statusCode?: number, error?: string }>}
 */
export function checkBeLocalServer() {
  return new Promise((resolve) => {
    const req = get("http://localhost:3000/", { timeout: 3000 }, (res) => {
      resolve({ responding: true, statusCode: res.statusCode });
    });
    req.on("error", (e) => {
      resolve({ responding: false, error: e.code || e.message });
    });
    req.on("timeout", () => {
      req.destroy();
      resolve({ responding: false, error: "TIMEOUT" });
    });
  });
}

/**
 * Check BE Dev Tools redirect by inspecting page scripts.
 * @param {string} domain - Domain to match
 * @param {object} [opts] - { cdpPort }
 */
export async function checkBeExtensionRedirect(domain, opts = {}) {
  const js = `
    window.__cbResult = ${extensionSnippets.beDevToolsPage};
    window.__cbDone = true;
  `.trim();
  const raw = await runJsInChrome(js, domain, opts);
  return parseResult(raw);
}

/**
 * Full BE Dev Tools check: local server + page redirect.
 */
export async function checkBeDevTools(domain, opts = {}) {
  const [server, redirect] = await Promise.all([
    checkBeLocalServer(),
    domain ? checkBeExtensionRedirect(domain, opts) : Promise.resolve(null),
  ]);

  const active = server.responding && (redirect ? redirect.active : true);
  return {
    active,
    server,
    redirect,
    hint: !server.responding
      ? "BE local server is NOT running on localhost:3000. Run 'npm start' in bookingengine-front."
      : redirect && !redirect.active
        ? "BE local server is running, but Dev Tools redirect is NOT active. Enable 'Override Frontend' in the BE Dev Tools extension."
        : "BE Dev Tools fully active — local server running and redirect enabled.",
  };
}

// ── CLI ─────────────────────────────────────────────────────────────────

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/extension-check.js")
);

if (isDirectRun) {
  const args = process.argv.slice(2);
  const target = args[0] || "all";
  const domain = args[1] || "cloudbeds-stage.com";

  const isTTY = process.stderr.isTTY;
  const BOLD = isTTY ? "\x1b[1m" : "";
  const DIM = isTTY ? "\x1b[2m" : "";
  const GREEN = isTTY ? "\x1b[32m" : "";
  const RED = isTTY ? "\x1b[31m" : "";
  const RESET = isTTY ? "\x1b[0m" : "";

  const results = {};

  try {
    if (target === "mfd" || target === "all") {
      process.stderr.write(`${BOLD}MFD Frontend Utility${RESET}\n`);
      try {
        const mfd = await checkMfdExtension(domain);
        results.mfdFrontendUtility = mfd;
        const color = mfd.active ? GREEN : RED;
        process.stderr.write(`  ${color}${mfd.active ? "ACTIVE" : "INACTIVE"}${RESET}\n`);
        process.stderr.write(`  ${DIM}${mfd.hint}${RESET}\n\n`);
      } catch (e) {
        results.mfdFrontendUtility = { active: false, error: e.message };
        process.stderr.write(`  ${RED}ERROR:${RESET} ${e.message}\n\n`);
      }
    }

    if (target === "be" || target === "all") {
      process.stderr.write(`${BOLD}BE Dev Tools${RESET}\n`);
      const beServer = await checkBeLocalServer();
      results.beLocalServer = beServer;
      const serverColor = beServer.responding ? GREEN : RED;
      process.stderr.write(`  Local server: ${serverColor}${beServer.responding ? "RUNNING" : "NOT RUNNING"}${RESET}\n`);

      if (target === "be" || target === "all") {
        try {
          const beRedirect = await checkBeExtensionRedirect(domain);
          results.beRedirect = beRedirect;
          const redirectColor = beRedirect.active ? GREEN : RED;
          process.stderr.write(`  Redirect: ${redirectColor}${beRedirect.active ? "ACTIVE" : "INACTIVE"}${RESET}\n`);
          process.stderr.write(`  ${DIM}${beRedirect.hint}${RESET}\n\n`);
        } catch (e) {
          results.beRedirect = { active: false, error: e.message };
          process.stderr.write(`  Redirect: ${RED}ERROR${RESET} — ${e.message}\n\n`);
        }
      }
    }

    process.stdout.write(JSON.stringify(results, null, 2) + "\n");
  } catch (e) {
    process.stderr.write(`${RED}Error:${RESET} ${e.message}\n`);
    process.exit(1);
  }
}
