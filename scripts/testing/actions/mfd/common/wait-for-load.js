/**
 * Wait for an MFD page to reach LOADED state.
 *
 * Wraps the page-detection library's waitForMfdState with sensible defaults
 * and structured JSON output for action script consumers.
 *
 * Usage (imported):
 *   import { waitForPageLoad } from "./common/wait-for-load.js";
 *   const result = await waitForPageLoad(domain, { expectedHash: "/dashboard" });
 *
 * Returns: { success, state, details, elapsed }
 */

import { PageState, waitForMfdState, detectMfdActiveTab } from "../../../page-detection.js";

/**
 * @param {string} domain - Domain to match in Chrome tabs
 * @param {object} [opts]
 * @param {string} [opts.expectedHash] - Expected hash route (e.g., "/dashboard")
 * @param {number} [opts.timeoutMs=30000]
 * @param {number} [opts.intervalMs=1000]
 * @param {number} [opts.cdpPort]
 * @returns {Promise<{ success: boolean, state: string, details: object, elapsed: number }>}
 */
export async function waitForPageLoad(domain, opts = {}) {
  const { expectedHash, timeoutMs = 30_000, intervalMs = 1_000, cdpPort } = opts;

  const result = await waitForMfdState(domain, {
    targetState: PageState.LOADED,
    timeoutMs,
    intervalMs,
    cdpPort,
  });

  const success = result.state === PageState.LOADED;

  if (success && expectedHash && result.details?.hash) {
    const actualHash = result.details.hash.replace(/^#/, "");
    const expected = expectedHash.replace(/^#?\/?/, "/");
    if (!actualHash.startsWith(expected)) {
      return {
        success: false,
        state: result.state,
        details: {
          ...result.details,
          mismatch: `Expected hash ${expected}, got ${actualHash}`,
        },
        elapsed: result.elapsed,
      };
    }
  }

  return {
    success,
    state: result.state,
    details: result.details || {},
    elapsed: result.elapsed || 0,
  };
}

/**
 * Quick sync check of current page state in active tab (macOS only).
 * Does NOT poll — returns immediately.
 */
export function checkCurrentPageState() {
  return detectMfdActiveTab();
}

export { PageState };
