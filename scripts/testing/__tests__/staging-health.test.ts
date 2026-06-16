import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

/**
 * Unit tests for staging-health.js with mocked HTTP.
 *
 * We test the checkStagingHealth function by mocking the http/https modules.
 */

// Mock http and https before importing the module
const mockResponses = new Map<string, { statusCode: number } | { error: string }>();

vi.mock("node:https", () => ({
  get: vi.fn((url: string, opts: unknown, cb: (res: { statusCode: number; resume: () => void }) => void) => {
    const response = mockResponses.get(url);
    if (response && "statusCode" in response) {
      setTimeout(() => cb({ statusCode: response.statusCode, resume: () => {} }), 0);
    }
    return {
      on: vi.fn((event: string, handler: (e?: { code: string }) => void) => {
        if (event === "error" && response && "error" in response) {
          setTimeout(() => handler({ code: response.error }), 0);
        }
        return { on: vi.fn() };
      }),
    };
  }),
}));

vi.mock("node:http", () => ({
  get: vi.fn((url: string, opts: unknown, cb: (res: { statusCode: number; resume: () => void }) => void) => {
    const response = mockResponses.get(url);
    if (response && "statusCode" in response) {
      setTimeout(() => cb({ statusCode: response.statusCode, resume: () => {} }), 0);
    }
    return {
      on: vi.fn((event: string, handler: (e?: { code: string }) => void) => {
        if (event === "error" && response && "error" in response) {
          setTimeout(() => handler({ code: response.error }), 0);
        }
        return { on: vi.fn() };
      }),
    };
  }),
}));

const { checkStagingHealth } = await import("../staging-health.js");

beforeEach(() => {
  mockResponses.clear();
});

describe("checkStagingHealth", () => {
  it("reports healthy when all checks return 200", async () => {
    mockResponses.set("https://hotels.cloudbeds-stage.com", { statusCode: 200 });
    mockResponses.set("https://signin.cloudbeds-stage.com", { statusCode: 200 });

    const result = await checkStagingHealth();

    expect(result.healthy).toBe(true);
    expect(result.checks).toHaveLength(2);
    expect(result.checks[0].name).toBe("mfd-staging");
    expect(result.checks[1].name).toBe("auth-staging");
  });

  it("reports healthy for 302 redirects", async () => {
    mockResponses.set("https://hotels.cloudbeds-stage.com", { statusCode: 302 });
    mockResponses.set("https://signin.cloudbeds-stage.com", { statusCode: 200 });

    const result = await checkStagingHealth();

    expect(result.healthy).toBe(true);
    expect(result.checks[0].ok).toBe(true);
  });

  it("reports unhealthy for 500 errors", async () => {
    mockResponses.set("https://hotels.cloudbeds-stage.com", { statusCode: 500 });
    mockResponses.set("https://signin.cloudbeds-stage.com", { statusCode: 200 });

    const result = await checkStagingHealth();

    expect(result.healthy).toBe(false);
    expect(result.checks[0].ok).toBe(false);
    expect(result.checks[0].status).toBe(500);
  });

  it("reports unhealthy for connection errors", async () => {
    mockResponses.set("https://hotels.cloudbeds-stage.com", { error: "ECONNREFUSED" });
    mockResponses.set("https://signin.cloudbeds-stage.com", { statusCode: 200 });

    const result = await checkStagingHealth();

    expect(result.healthy).toBe(false);
    expect(result.checks[0].ok).toBe(false);
  });

  it("includes booking engine check when checkBe is true", async () => {
    mockResponses.set("https://hotels.cloudbeds-stage.com", { statusCode: 200 });
    mockResponses.set("https://signin.cloudbeds-stage.com", { statusCode: 200 });
    mockResponses.set("https://booking.cloudbeds-stage.com", { statusCode: 200 });

    const result = await checkStagingHealth({ checkBe: true });

    expect(result.checks).toHaveLength(3);
    expect(result.checks[2].name).toBe("booking-engine-staging");
  });

  it("includes localhost check when checkLocal is true", async () => {
    mockResponses.set("https://hotels.cloudbeds-stage.com", { statusCode: 200 });
    mockResponses.set("https://signin.cloudbeds-stage.com", { statusCode: 200 });
    mockResponses.set("http://localhost:3000", { statusCode: 200 });

    const result = await checkStagingHealth({ checkLocal: true });

    expect(result.checks).toHaveLength(3);
    expect(result.checks[2].name).toBe("localhost-3000");
  });

  it("each check includes elapsed time", async () => {
    mockResponses.set("https://hotels.cloudbeds-stage.com", { statusCode: 200 });
    mockResponses.set("https://signin.cloudbeds-stage.com", { statusCode: 200 });

    const result = await checkStagingHealth();

    for (const check of result.checks) {
      expect(check.elapsed).toBeTypeOf("number");
      expect(check.elapsed).toBeGreaterThanOrEqual(0);
    }
  });
});
