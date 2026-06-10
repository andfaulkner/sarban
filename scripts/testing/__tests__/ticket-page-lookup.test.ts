import { describe, it, expect } from "vitest";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));

const { lookupTargets } = await import("../ticket-page-lookup.js");

const mapFile = join(__dirname, "..", "..", "..", ".claude", "testing", "ticket-page-map.yaml");

describe("lookupTargets", () => {
  describe("component lookups", () => {
    it("resolves Payments component to payments route", () => {
      const result = lookupTargets(
        { components: ["Payments"], labels: [], repos: [] },
        { mapFile },
      );
      expect(result.targets).toContain("/#/cloudbeds_payments");
      expect(result.sources).toHaveLength(1);
      expect(result.sources[0].type).toBe("component");
    });

    it("resolves Reservations component", () => {
      const result = lookupTargets(
        { components: ["Reservations"], labels: [], repos: [] },
        { mapFile },
      );
      expect(result.targets).toContain("/#/reservations");
    });

    it("resolves Dashboard component", () => {
      const result = lookupTargets(
        { components: ["Dashboard"], labels: [], repos: [] },
        { mapFile },
      );
      expect(result.targets).toContain("/#/dashboard");
    });

    it("resolves Folio component to reservations", () => {
      const result = lookupTargets(
        { components: ["Folio"], labels: [], repos: [] },
        { mapFile },
      );
      expect(result.targets).toContain("/#/reservations");
    });

    it("resolves Housekeeping component", () => {
      const result = lookupTargets(
        { components: ["Housekeeping"], labels: [], repos: [] },
        { mapFile },
      );
      expect(result.targets).toContain("/#/housekeeping");
    });

    it("returns empty for unknown component", () => {
      const result = lookupTargets(
        { components: ["NonexistentComponent"], labels: [], repos: [] },
        { mapFile },
      );
      expect(result.targets).toHaveLength(0);
      expect(result.sources).toHaveLength(0);
    });
  });

  describe("label lookups", () => {
    it("resolves booking-engine label to app target", () => {
      const result = lookupTargets(
        { components: [], labels: ["booking-engine"], repos: [] },
        { mapFile },
      );
      expect(result.targets).toContain("app:booking-engine");
    });

    it("resolves pbl label to app target", () => {
      const result = lookupTargets(
        { components: [], labels: ["pbl"], repos: [] },
        { mapFile },
      );
      expect(result.targets).toContain("app:pbl");
    });

    it("resolves pay-by-link alias to app:pbl", () => {
      const result = lookupTargets(
        { components: [], labels: ["pay-by-link"], repos: [] },
        { mapFile },
      );
      expect(result.targets).toContain("app:pbl");
    });

    it("returns empty for unknown label", () => {
      const result = lookupTargets(
        { components: [], labels: ["unknown-label"], repos: [] },
        { mapFile },
      );
      expect(result.targets).toHaveLength(0);
    });
  });

  describe("repo lookups", () => {
    it("resolves mfd-payments repo to payments route", () => {
      const result = lookupTargets(
        { components: [], labels: [], repos: ["mfd-payments"] },
        { mapFile },
      );
      expect(result.targets).toContain("/#/cloudbeds_payments");
    });

    it("resolves mfd-heads-and-beds to reservations", () => {
      const result = lookupTargets(
        { components: [], labels: [], repos: ["mfd-heads-and-beds"] },
        { mapFile },
      );
      expect(result.targets).toContain("/#/reservations");
    });

    it("resolves mfd-core to multiple routes", () => {
      const result = lookupTargets(
        { components: [], labels: [], repos: ["mfd-core"] },
        { mapFile },
      );
      expect(result.targets).toContain("/#/dashboard");
      expect(result.targets).toContain("/#/reservations");
    });

    it("resolves bookingengine-front to booking engine app", () => {
      const result = lookupTargets(
        { components: [], labels: [], repos: ["bookingengine-front"] },
        { mapFile },
      );
      expect(result.targets).toContain("app:booking-engine");
    });

    it("resolves payment-sdk-workspaces subpackage paths", () => {
      const result = lookupTargets(
        { components: [], labels: [], repos: ["payment-sdk-workspaces/packages/pbl"] },
        { mapFile },
      );
      expect(result.targets).toContain("app:pbl");
    });

    it("resolves payment-sdk to both BE and PBL", () => {
      const result = lookupTargets(
        { components: [], labels: [], repos: ["payment-sdk-workspaces/packages/payment-sdk"] },
        { mapFile },
      );
      expect(result.targets).toContain("app:booking-engine");
      expect(result.targets).toContain("app:pbl");
    });

    it("resolves payment-tokenization to MFD payment pages", () => {
      const result = lookupTargets(
        { components: [], labels: [], repos: ["payment-sdk-workspaces/packages/payment-tokenization"] },
        { mapFile },
      );
      expect(result.targets).toContain("/#/cloudbeds_payments");
      expect(result.targets).toContain("/#/reservations");
    });
  });

  describe("combined signal lookups", () => {
    it("deduplicates targets from multiple signals", () => {
      const result = lookupTargets(
        {
          components: ["Payments"],
          labels: ["mfd-payments"],
          repos: ["mfd-payments"],
        },
        { mapFile },
      );
      // All three signals map to /#/cloudbeds_payments but should appear only once
      const paymentTargets = result.targets.filter((t) => t === "/#/cloudbeds_payments");
      expect(paymentTargets).toHaveLength(1);
    });

    it("collects targets from different signal types", () => {
      const result = lookupTargets(
        {
          components: ["Payments"],
          labels: ["booking-engine"],
          repos: [],
        },
        { mapFile },
      );
      expect(result.targets).toContain("/#/cloudbeds_payments");
      expect(result.targets).toContain("app:booking-engine");
      expect(result.sources).toHaveLength(2);
    });

    it("tracks source for each signal", () => {
      const result = lookupTargets(
        {
          components: ["Reservations"],
          labels: [],
          repos: ["mfd-payments"],
        },
        { mapFile },
      );
      expect(result.sources).toHaveLength(2);
      expect(result.sources.find((s) => s.type === "component")?.signal).toBe("Reservations");
      expect(result.sources.find((s) => s.type === "repo")?.signal).toBe("mfd-payments");
    });
  });

  describe("edge cases", () => {
    it("handles empty signals", () => {
      const result = lookupTargets(
        { components: [], labels: [], repos: [] },
        { mapFile },
      );
      expect(result.targets).toHaveLength(0);
      expect(result.sources).toHaveLength(0);
    });

    it("handles all undefined signals", () => {
      const result = lookupTargets({}, { mapFile });
      expect(result.targets).toHaveLength(0);
    });

    it("handles multiple components", () => {
      const result = lookupTargets(
        { components: ["Payments", "Reservations"], labels: [], repos: [] },
        { mapFile },
      );
      expect(result.targets).toContain("/#/cloudbeds_payments");
      expect(result.targets).toContain("/#/reservations");
      expect(result.sources).toHaveLength(2);
    });
  });
});
