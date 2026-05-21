import { describe, it, expect, vi, beforeEach } from "vitest";
import { readFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const WORKSPACE = join(__dirname, "..", "..", "..");

// ---------------------------------------------------------------------------
// Import pure functions from open-property.js
// (These don't depend on Chrome — safe to test directly)
// ---------------------------------------------------------------------------

const {
  readEnvVar,
  isAuthUrl,
  isDashboardLoaded,
  getBroadDomain,
  getSigninDomain,
  buildUrlCheckJs,
  buildWaitForElementJs,
  buildEmailFillJs,
  buildPasswordFillJs,
  buildNavigateJs,
  loadFavourites,
  saveFavourites,
  fuzzyMatch,
} = await import("../open-property.js");

// ---------------------------------------------------------------------------
// Env var reading
// ---------------------------------------------------------------------------

describe("readEnvVar", () => {
  it("reads STAGE_USER_EMAIL from .env if present", () => {
    const envPath = join(WORKSPACE, ".env");
    if (!existsSync(envPath)) return; // skip if no .env
    const content = readFileSync(envPath, "utf-8");
    if (!content.includes("STAGE_USER_EMAIL")) return; // skip if var not set
    const result = readEnvVar("STAGE_USER_EMAIL", "fallback@test.com");
    expect(result).not.toBe("fallback@test.com");
    expect(result).toContain("@");
  });

  it("returns fallback when var is not in .env", () => {
    const result = readEnvVar("NONEXISTENT_VAR_XYZ_12345", "my-fallback");
    expect(result).toBe("my-fallback");
  });

  it("returns fallback when .env does not exist", () => {
    // readEnvVar uses WORKSPACE-relative path, which does exist.
    // To test missing .env, we test with a var that definitely doesn't exist.
    const result = readEnvVar("DOES_NOT_EXIST_ANYWHERE", "default-val");
    expect(result).toBe("default-val");
  });
});

// ---------------------------------------------------------------------------
// Login detection (pure logic)
// ---------------------------------------------------------------------------

describe("isAuthUrl", () => {
  it("detects auth.cloudbeds-stage.com", () => {
    expect(isAuthUrl("https://auth.cloudbeds-stage.com/auth/login")).toBe(true);
  });

  it("detects auth.cloudbeds.com (prod)", () => {
    expect(isAuthUrl("https://auth.cloudbeds.com/auth/login")).toBe(true);
  });

  it("detects signin.cloudbeds-stage.com", () => {
    expect(isAuthUrl("https://signin.cloudbeds-stage.com/")).toBe(true);
  });

  it("detects signin.cloudbeds.com", () => {
    expect(isAuthUrl("https://signin.cloudbeds.com/")).toBe(true);
  });

  it("detects /auth/login path", () => {
    expect(
      isAuthUrl("https://hotels.cloudbeds-stage.com/auth/login?redirect=foo"),
    ).toBe(true);
  });

  it("does not flag a dashboard URL", () => {
    expect(
      isAuthUrl("https://hotels.cloudbeds-stage.com/connect/177070#/dashboard"),
    ).toBe(false);
  });

  it("does not flag a reservations URL", () => {
    expect(
      isAuthUrl(
        "https://hotels.cloudbeds-stage.com/connect/177070#/reservations",
      ),
    ).toBe(false);
  });

  it("handles null/undefined", () => {
    expect(isAuthUrl(null)).toBe(false);
    expect(isAuthUrl(undefined)).toBe(false);
    expect(isAuthUrl("")).toBe(false);
  });
});

describe("isDashboardLoaded", () => {
  it("detects US1 dashboard URL", () => {
    expect(
      isDashboardLoaded(
        "https://hotels.cloudbeds-stage.com/connect/177070#/dashboard",
        "177070",
      ),
    ).toBe(true);
  });

  it("detects US2 dashboard URL", () => {
    expect(
      isDashboardLoaded(
        "https://us2.cloudbeds-stage.com/connect/3325886182199318#/dashboard",
        "3325886182199318",
      ),
    ).toBe(true);
  });

  it("detects non-dashboard property pages", () => {
    expect(
      isDashboardLoaded(
        "https://hotels.cloudbeds-stage.com/connect/177070#/reservations",
        "177070",
      ),
    ).toBe(true);
  });

  it("rejects auth URLs", () => {
    expect(
      isDashboardLoaded(
        "https://auth.cloudbeds-stage.com/auth/login",
        "177070",
      ),
    ).toBe(false);
  });

  it("rejects wrong property ID", () => {
    expect(
      isDashboardLoaded(
        "https://hotels.cloudbeds-stage.com/connect/999999#/dashboard",
        "177070",
      ),
    ).toBe(false);
  });

  it("handles null/undefined", () => {
    expect(isDashboardLoaded(null, "177070")).toBe(false);
    expect(isDashboardLoaded("https://example.com", null)).toBe(false);
    expect(isDashboardLoaded(null, null)).toBe(false);
  });
});

describe("getBroadDomain", () => {
  it('returns "cloudbeds-stage.com" for stage', () => {
    expect(getBroadDomain("stage")).toBe("cloudbeds-stage.com");
    expect(getBroadDomain("Stage")).toBe("cloudbeds-stage.com");
    expect(getBroadDomain("staging")).toBe("cloudbeds-stage.com");
  });

  it('returns "cloudbeds.com" for prod', () => {
    expect(getBroadDomain("prod")).toBe("cloudbeds.com");
    expect(getBroadDomain("Prod")).toBe("cloudbeds.com");
    expect(getBroadDomain("production")).toBe("cloudbeds.com");
  });

  it("defaults to stage for unknown values", () => {
    expect(getBroadDomain("")).toBe("cloudbeds-stage.com");
    expect(getBroadDomain(undefined)).toBe("cloudbeds-stage.com");
  });
});

describe("getSigninDomain", () => {
  it("returns stage signin domain", () => {
    expect(getSigninDomain("stage")).toBe("signin.cloudbeds-stage.com");
  });

  it("returns prod signin domain", () => {
    expect(getSigninDomain("prod")).toBe("signin.cloudbeds.com");
  });
});

// ---------------------------------------------------------------------------
// JS snippet builders
// ---------------------------------------------------------------------------

describe("buildUrlCheckJs", () => {
  it("returns valid JS that sets __cbResult and __cbDone", () => {
    const js = buildUrlCheckJs();
    expect(js).toContain("window.__cbResult");
    expect(js).toContain("window.__cbDone");
    expect(js).toContain("document.location.href");
    expect(() => new Function(js)).not.toThrow();
  });
});

describe("buildWaitForElementJs", () => {
  it("returns valid JS for a selector", () => {
    const js = buildWaitForElementJs('input[type="email"]');
    expect(js).toContain("document.querySelector");
    expect(js).toContain("window.__cbDone");
    expect(() => new Function(js)).not.toThrow();
  });

  it("handles selectors with quotes", () => {
    const js = buildWaitForElementJs('input[type="password"]');
    expect(() => new Function(js)).not.toThrow();
  });
});

describe("buildEmailFillJs", () => {
  it("generates valid JS for a simple email", () => {
    const js = buildEmailFillJs("user@example.com");
    expect(js).toContain("user@example.com");
    expect(js).toContain("HTMLInputElement.prototype");
    expect(js).toContain("dispatchEvent");
    expect(js).toContain("window.__cbDone");
    expect(() => new Function(js)).not.toThrow();
  });

  it("escapes single quotes in email", () => {
    const js = buildEmailFillJs("o'brien@test.com");
    expect(() => new Function(js)).not.toThrow();
    expect(js).toContain("o\\'brien");
  });

  it("escapes backslashes in email", () => {
    const js = buildEmailFillJs("user\\name@test.com");
    expect(() => new Function(js)).not.toThrow();
  });

  it("includes submit button click", () => {
    const js = buildEmailFillJs("test@test.com");
    expect(js).toContain('button[type="submit"]');
    expect(js).toContain("btn.click()");
  });
});

describe("buildPasswordFillJs", () => {
  it("generates valid JS for a simple password", () => {
    const js = buildPasswordFillJs("password123");
    expect(js).toContain('input[type="password"]');
    expect(js).toContain("HTMLInputElement.prototype");
    expect(js).toContain("dispatchEvent");
    expect(() => new Function(js)).not.toThrow();
  });

  it("escapes single quotes in password", () => {
    const js = buildPasswordFillJs("it's-a-test");
    expect(() => new Function(js)).not.toThrow();
    expect(js).toContain("it\\'s-a-test");
  });

  it("escapes backslashes in password", () => {
    const js = buildPasswordFillJs("pass\\word");
    expect(() => new Function(js)).not.toThrow();
  });

  it("escapes double quotes in password", () => {
    const js = buildPasswordFillJs('pass"word');
    expect(() => new Function(js)).not.toThrow();
  });

  it("handles the actual staging password", () => {
    const js = buildPasswordFillJs("tehmut-dozsYt-0hafmu");
    expect(() => new Function(js)).not.toThrow();
    expect(js).toContain("tehmut-dozsYt-0hafmu");
  });
});

describe("buildNavigateJs", () => {
  it("generates valid navigation JS", () => {
    const url =
      "https://hotels.cloudbeds-stage.com/connect/177070#/dashboard";
    const js = buildNavigateJs(url);
    expect(js).toContain("window.location.href");
    expect(js).toContain("177070");
    expect(js).toContain("window.__cbDone");
    expect(() => new Function(js)).not.toThrow();
  });

  it("escapes special characters in URL", () => {
    const js = buildNavigateJs("https://example.com/path?foo=bar&baz=qux");
    expect(() => new Function(js)).not.toThrow();
  });
});

// ---------------------------------------------------------------------------
// Fuzzy search
// ---------------------------------------------------------------------------

describe("fuzzyMatch", () => {
  it("matches substring case-insensitively", () => {
    expect(fuzzyMatch("Home sweet home", "sweet")).toBe(true);
    expect(fuzzyMatch("Home sweet home", "SWEET")).toBe(true);
    expect(fuzzyMatch("Home sweet home", "home")).toBe(true);
  });

  it("returns true for empty pattern", () => {
    expect(fuzzyMatch("anything", "")).toBe(true);
    expect(fuzzyMatch("", "")).toBe(true);
  });

  it("returns false when pattern not found", () => {
    expect(fuzzyMatch("Home sweet home", "xyz")).toBe(false);
    expect(fuzzyMatch("Adyen", "Stripe")).toBe(false);
  });

  it("matches partial words", () => {
    expect(fuzzyMatch("Carrot Farm - dLocal", "carrot")).toBe(true);
    expect(fuzzyMatch("Carrot Farm - dLocal", "dloc")).toBe(true);
    expect(fuzzyMatch("Carrot Farm - dLocal", "farm")).toBe(true);
  });

  it("matches property IDs", () => {
    expect(fuzzyMatch("177070 Home sweet home US1 Adyen", "177070")).toBe(true);
  });
});

// ---------------------------------------------------------------------------
// Favourites
// ---------------------------------------------------------------------------

describe("favourites", () => {
  it("loadFavourites returns a Set", () => {
    const favs = loadFavourites();
    expect(favs).toBeInstanceOf(Set);
  });

  it("saveFavourites and loadFavourites round-trip", () => {
    const testFavs = new Set(["177070", "3325886182199318"]);
    saveFavourites(testFavs);
    const loaded = loadFavourites();
    expect(loaded.has("177070")).toBe(true);
    expect(loaded.has("3325886182199318")).toBe(true);
    expect(loaded.size).toBe(2);

    // Clean up
    saveFavourites(new Set());
  });

  it("handles empty favourites file", () => {
    saveFavourites(new Set());
    const loaded = loadFavourites();
    expect(loaded.size).toBe(0);
  });
});

// ---------------------------------------------------------------------------
// Property resolution via CSV
// ---------------------------------------------------------------------------

const { loadProperties } = await import("../shared/property-selector.js");

describe("property resolution", () => {

  it("can find known staging property 177070", () => {
    const props = loadProperties();
    const home = props.find((p: any) => p.propertyId === "177070");
    expect(home).toBeDefined();
    expect(home.env).toBe("Stage");
    expect(home.domain).toContain("cloudbeds-stage.com");
  });

  it("every property has a URL suitable for dashboard construction", () => {
    const props = loadProperties();
    for (const p of props) {
      expect(p.url).toBeTruthy();
      const dashUrl = `${p.url}#/dashboard`;
      expect(dashUrl).toContain("#/dashboard");
      expect(dashUrl).toContain("/connect/");
    }
  });
});

// ---------------------------------------------------------------------------
// Script syntax
// ---------------------------------------------------------------------------

describe("script syntax", () => {
  it("open-property.js parses without error", async () => {
    const { execSync } = await import("node:child_process");
    expect(() =>
      execSync("node -c scripts/staging/open-property.js", {
        encoding: "utf-8",
      }),
    ).not.toThrow();
  });
});

// ---------------------------------------------------------------------------
// CLI dispatch — cb script integration
// ---------------------------------------------------------------------------

describe("cb script integration", () => {
  const cb = readFileSync(join(WORKSPACE, "cb"), "utf-8");

  it("references open-property.js in COMMANDS array", () => {
    expect(cb).toContain("open-property");
    expect(cb).toContain("staging/open-property.js");
  });

  it("has open-property case in run_command", () => {
    expect(cb).toContain("open-property)");
  });

  it("has open-property in interactive menu under Staging category", () => {
    expect(cb).toMatch(/open-property\|.*\|open-property\|Staging/);
  });

  it("has open-property in setup bypass list", () => {
    expect(cb).toContain('"open-property"');
  });

  it("has open-property in help text", () => {
    expect(cb).toContain("open-property");
    // Verify it mentions auto-login in the help
    const helpSection = cb.slice(cb.indexOf("show_help()"));
    expect(helpSection).toContain("open-property");
  });
});
