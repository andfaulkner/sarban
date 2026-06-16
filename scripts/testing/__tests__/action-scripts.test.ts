import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const actionsDir = join(__dirname, "..", "actions");

/**
 * Tests for action script argument validation.
 *
 * These tests verify that action scripts correctly validate their required
 * arguments (property ID, reservation ID, routes, etc.) and return proper
 * error responses. We test this by reading the source files and verifying
 * the validation patterns, since actually importing the modules would require
 * mocking the chrome-api and open-property dependencies.
 */

function readScript(path: string): string {
  return readFileSync(join(actionsDir, path), "utf-8");
}

describe("MFD action script conventions", () => {
  const mfdScripts = [
    "mfd/login.js",
    "mfd/navigate-to-page.js",
    "mfd/open-reservation.js",
    "mfd/open-reservation-folio.js",
    "mfd/open-reservation-details.js",
    "mfd/open-dashboard.js",
    "mfd/open-payments-overview.js",
    "mfd/open-calendar.js",
    "mfd/open-manage.js",
    "mfd/open-housekeeping.js",
    "mfd/open-reservations.js",
    "mfd/open-accounting.js",
    "mfd/open-insights.js",
    "mfd/open-reports.js",
    "mfd/open-inbox.js",
  ];

  for (const scriptPath of mfdScripts) {
    describe(scriptPath, () => {
      let source: string;

      try {
        source = readScript(scriptPath);
      } catch {
        it.skip(`file not found: ${scriptPath}`, () => {});
        return;
      }

      it("uses ESM imports (import, not require)", () => {
        expect(source).toMatch(/^import\s/m);
        expect(source).not.toMatch(/\brequire\s*\(/);
      });

      it("has a JSON output function", () => {
        expect(source).toMatch(/JSON\.stringify/);
      });

      it("exports a named function", () => {
        expect(source).toMatch(/export\s+\{|export\s+(async\s+)?function/);
      });

      it("has a CLI entry point guard", () => {
        expect(source).toMatch(/isDirectRun/);
      });

      it("uses parseArgs for CLI argument parsing", () => {
        expect(source).toMatch(/parseArgs/);
      });
    });
  }
});

describe("navigate-to-page.js argument validation", () => {
  const source = readScript("mfd/navigate-to-page.js");

  it("requires --route argument", () => {
    expect(source).toMatch(/route.*type.*"string"/);
    expect(source).toMatch(/Missing.*--route/);
  });

  it("normalizes route to start with /", () => {
    expect(source).toMatch(/startsWith\("\/"\)/);
  });

  it("returns error status for missing route", () => {
    expect(source).toMatch(/status:.*"error".*error:.*"Missing.*--route/s);
  });
});

describe("open-reservation.js argument validation", () => {
  const source = readScript("mfd/open-reservation.js");

  it("requires --reservation-id argument", () => {
    expect(source).toMatch(/reservation-id.*type.*"string"/);
    expect(source).toMatch(/Missing.*--reservation-id/);
  });

  it("delegates to navigateToPage", () => {
    expect(source).toMatch(/navigateToPage/);
    expect(source).toMatch(/\/reservations\//);
  });
});

describe("open-reservation-folio.js argument validation", () => {
  let source: string;
  try {
    source = readScript("mfd/open-reservation-folio.js");
  } catch {
    it.skip("file not found", () => {});
    return;
  }

  it("requires reservation-id argument", () => {
    expect(source).toMatch(/reservation-id/);
  });

  it("navigates to a folio route", () => {
    expect(source).toMatch(/folio|reservations/i);
  });
});

describe("BE action scripts", () => {
  const beScripts = [
    "be/open-booking-engine.js",
    "be/check-extension.js",
    "be/start-dev-server.js",
  ];

  for (const scriptPath of beScripts) {
    describe(scriptPath, () => {
      let source: string;
      try {
        source = readScript(scriptPath);
      } catch {
        it.skip(`file not found: ${scriptPath}`, () => {});
        return;
      }

      it("uses ESM imports", () => {
        expect(source).toMatch(/^import\s/m);
      });

      it("exports a named function", () => {
        expect(source).toMatch(/export\s+\{|export\s+(async\s+)?function/);
      });
    });
  }
});

describe("PBL action scripts", () => {
  const pblScripts = [
    "pbl/open-pbl-page.js",
    "pbl/verify-payment-form.js",
    "pbl/start-local-pbl.js",
  ];

  for (const scriptPath of pblScripts) {
    describe(scriptPath, () => {
      let source: string;
      try {
        source = readScript(scriptPath);
      } catch {
        it.skip(`file not found: ${scriptPath}`, () => {});
        return;
      }

      it("uses ESM imports", () => {
        expect(source).toMatch(/^import\s/m);
      });

      it("exports a named function", () => {
        expect(source).toMatch(/export\s+\{|export\s+(async\s+)?function/);
      });
    });
  }
});

describe("workflow scripts", () => {
  const workflows = [
    "mfd/workflows/reservation-to-folio.js",
    "mfd/workflows/reservation-add-payment.js",
    "mfd/workflows/settings-finance.js",
    "mfd/workflows/settings-accommodations.js",
    "mfd/workflows/settings-policies.js",
  ];

  for (const scriptPath of workflows) {
    describe(scriptPath, () => {
      let source: string;
      try {
        source = readScript(scriptPath);
      } catch {
        it.skip(`file not found: ${scriptPath}`, () => {});
        return;
      }

      it("imports from other action scripts (composition)", () => {
        expect(source).toMatch(/import.*from.*"\.\.\/|import.*from.*"\.\/common/);
      });

      it("does NOT include login logic", () => {
        // Workflows should not handle login — that's a prerequisite
        expect(source).not.toMatch(/buildEmailFillJs|buildPasswordFillJs/);
      });

      it("exports a named function", () => {
        expect(source).toMatch(/export\s+\{|export\s+(async\s+)?function/);
      });
    });
  }
});
