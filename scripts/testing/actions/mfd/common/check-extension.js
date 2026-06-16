/**
 * Check MFD Frontend Utility extension state.
 *
 * Thin wrapper around extension-check.js for use in action scripts.
 * Returns a structured result indicating whether local dev code is being served.
 *
 * Usage (imported):
 *   import { verifyMfdExtension } from "./common/check-extension.js";
 *   const result = await verifyMfdExtension(domain);
 *   if (!result.active) console.warn(result.hint);
 */

import { checkMfdExtension, checkMfdExtensionActiveTab } from "../../../extension-check.js";

/**
 * Verify MFD Frontend Utility is active on the given domain.
 * @param {string} domain - Domain to match
 * @param {object} [opts] - { cdpPort, useActiveTab }
 * @returns {Promise<{ active: boolean, frontUrl?: string, hint: string }>}
 */
export async function verifyMfdExtension(domain, opts = {}) {
  if (opts.useActiveTab) {
    return checkMfdExtensionActiveTab();
  }
  return checkMfdExtension(domain, opts);
}
