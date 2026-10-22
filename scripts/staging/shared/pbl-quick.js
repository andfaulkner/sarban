/**
 * Pure, Chrome-free helpers for PBL "quick create": payment-option parsing,
 * property ranking, and set-cover planning. No I/O — safe to unit test
 * directly against synthetic property objects.
 */

/** The six PBL guest-page payment option keys, in display/expansion order. */
export const PAYMENT_OPTIONS = [
  { key: "wallets", column: "Google / Apple Pay" },
  { key: "paypal", column: "Paypal" },
  { key: "affirm", column: "Affirm" },
  { key: "bank-transfer", column: "Bank Transfer" },
  { key: "oxxo", column: "OXXO" },
  { key: "co-badged", column: "Co-badged cards" },
];

const OPTION_KEYS = PAYMENT_OPTIONS.map((o) => o.key);
const STRIPE_PLATFORM_GATEWAY = "Stripe Platform (CBPay)";

/**
 * Parses a user-supplied payment-option list into canonical option keys.
 *
 * Splits on commas/whitespace, lowercases and trims each token, and drops
 * duplicates (keeping first-occurrence order). A token of "all" anywhere in
 * the list short-circuits to every key in `PAYMENT_OPTIONS` order.
 *
 * @throws {Error} `Unknown payment option "x". Valid: ...` when a token is
 *   neither a known key nor "all".
 */
export function parsePaymentOptions(text) {
  const tokens = String(text)
    .split(/[,\s]+/)
    .map((t) => t.trim().toLowerCase())
    .filter(Boolean);

  if (tokens.includes("all")) return [...OPTION_KEYS];

  const validList = [...OPTION_KEYS, "all"].join(", ");
  const seen = new Set();
  const result = [];
  for (const token of tokens) {
    if (!OPTION_KEYS.includes(token)) {
      throw new Error(`Unknown payment option "${token}". Valid: ${validList}`);
    }
    if (!seen.has(token)) {
      seen.add(token);
      result.push(token);
    }
  }
  return result;
}

/**
 * Ranks PBL-eligible properties for quick-create.
 *
 * Keeps only `pbl === true` properties not in `Live` mode, then sorts by
 * `optionCount` descending; ties prefer the `Stripe Platform (CBPay)`
 * gateway, then fall back to original catalog order (stable).
 */
export function rankQuickCandidates(properties) {
  const eligible = properties.filter((p) => p.pbl === true && p.mode !== "Live");
  return eligible
    .map((property, index) => ({ property, index }))
    .sort((a, b) => {
      const byCount = b.property.optionCount - a.property.optionCount;
      if (byCount !== 0) return byCount;
      const aStripe = a.property.gateway === STRIPE_PLATFORM_GATEWAY ? 0 : 1;
      const bStripe = b.property.gateway === STRIPE_PLATFORM_GATEWAY ? 0 : 1;
      if (aStripe !== bStripe) return aStripe - bStripe;
      return a.index - b.index;
    })
    .map((entry) => entry.property);
}

/**
 * Plans which ranked PBL properties cover a set of requested payment
 * options.
 *
 * - Default (`onePerOption: false`): greedy set cover. Repeatedly picks the
 *   highest-ranked remaining candidate that covers the most still-uncovered
 *   options, until every option is covered or no remaining candidate covers
 *   any of them (those land in `uncovered`).
 * - `onePerOption: true`: emits one plan entry per requested option (in the
 *   order given in `options`), each using the highest-ranked candidate that
 *   offers it; an option no candidate offers lands in `uncovered`.
 *
 * @returns {{plan: Array<{property: object, options: string[]}>, uncovered: string[]}}
 */
export function planOptionCover(properties, options, { onePerOption = false } = {}) {
  const candidates = rankQuickCandidates(properties);

  if (onePerOption) {
    const plan = [];
    const uncovered = [];
    for (const option of options) {
      const match = candidates.find((p) => p.paymentOptions?.[option] === true);
      if (match) {
        plan.push({ property: match, options: [option] });
      } else {
        uncovered.push(option);
      }
    }
    return { plan, uncovered };
  }

  const remaining = new Set(options);
  const plan = [];
  while (remaining.size > 0) {
    let best = null;
    let bestCovered = [];
    for (const property of candidates) {
      const covered = [...remaining].filter((opt) => property.paymentOptions?.[opt] === true);
      if (covered.length > bestCovered.length) {
        best = property;
        bestCovered = covered;
      }
    }
    if (!best || bestCovered.length === 0) break;
    plan.push({ property: best, options: bestCovered });
    for (const opt of bestCovered) remaining.delete(opt);
  }

  return { plan, uncovered: [...remaining] };
}
