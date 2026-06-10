/**
 * Check BE Dev Tools extension state.
 *
 * Thin wrapper around extension-check.js for use in BE action scripts.
 * Returns a structured result indicating whether local dev code is being served.
 *
 * Usage (imported):
 *   import { checkBeExtension } from "./check-extension.js";
 *   const result = await checkBeExtension(domain);
 *   if (!result.active) console.warn(result.hint);
 */

import { checkBeDevTools } from "../../extension-check.js";

/**
 * Verify BE Dev Tools is active on the given domain.
 * @param {string} [domain] - Domain to match
 * @param {object} [opts] - { cdpPort }
 * @returns {Promise<{ active: boolean, server, redirect?, hint: string }>}
 */
export async function checkBeExtension(domain, opts = {}) {
  return checkBeDevTools(domain, opts);
}
