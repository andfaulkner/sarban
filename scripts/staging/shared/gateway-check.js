/**
 * Pre-flight check that a property has a gateway MFD will accept for Pay By Link.
 * Mirrors PropertyGatewayStatusChecker::isActiveGatewayAvailableForPaymentProcessing.
 */

export const PBL_PROCESSORS = ["DLocalGateway", "StripePlatformGateway", "StripeConnectGateway"];

/**
 * Maps an MFD domain to the payments-configuration API host that serves it.
 * Covers both stage (`*-stage.com`) and prod (`cloudbeds.com`) domains.
 */
export function apiHostFor(domain) {
  const isStage = domain.endsWith(".cloudbeds-stage.com") || domain === "hotels.cloudbeds-stage.com";
  const isUs2 = domain.startsWith("us2.");
  if (isStage) return isUs2 ? "api.us2.cloudbeds-stage.com" : "api.us1.cloudbeds-stage.com";
  return isUs2 ? "api.us2.cloudbeds.com" : "api.us1.cloudbeds.com";
}

export function isProcessorReadyForPbl(processor) {
  return (
    PBL_PROCESSORS.includes(processor?.name) &&
    processor.enabled === true &&
    (processor.status === "VERIFIED" ||
      (processor.name === "StripePlatformGateway" &&
        processor.gatewayOptions?.data?.verificationInfo?.status?.chargesEnabled === true))
  );
}

export function summarizeProcessors(config) {
  const processors = config?.processor;
  if (!Array.isArray(processors) || processors.length === 0) return "(no processors)";
  return processors
    .map((p) => {
      const chargesDisabled = p.gatewayOptions?.data?.verificationInfo?.status?.chargesEnabled === false;
      return `${p.name}:${p.status}${chargesDisabled ? " (charges disabled)" : ""}`;
    })
    .join(", ");
}

export async function checkPblGateway(domain, propertyId, { timeoutMs = 15000 } = {}) {
  try {
    const url = `https://${apiHostFor(domain)}/payments-configuration/v1.0/property?propertyId=${encodeURIComponent(propertyId)}`;
    const res = await fetch(url, {
      headers: { "X-Property-Id": String(propertyId), Origin: `https://${domain}` },
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const config = await res.json();
    const processors = Array.isArray(config?.processor) ? config.processor : [];
    return { ready: processors.some(isProcessorReadyForPbl), summary: summarizeProcessors(config) };
  } catch (e) {
    return { ready: null, summary: e.message };
  }
}
