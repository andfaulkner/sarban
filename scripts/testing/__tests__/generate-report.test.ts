import { describe, it, expect, beforeEach, afterEach } from "vitest";
import { readFileSync, existsSync, mkdirSync, rmSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));

// We can't directly import generate-report.js because it imports the template
// at runtime. Instead, test the generation logic by invoking it as a subprocess
// or by importing the module.

// For unit testing, import the module's generateReport function.
const { generateReport } = await import("../generate-report.js");

const testOutputDir = join(__dirname, "..", "..", "..", ".test-reports", "__test-output__");

beforeEach(() => {
  if (!existsSync(testOutputDir)) mkdirSync(testOutputDir, { recursive: true });
});

afterEach(() => {
  if (existsSync(testOutputDir)) rmSync(testOutputDir, { recursive: true, force: true });
});

describe("generateReport", () => {
  const sampleData = {
    title: "PAYM-1234: Test payment form validation",
    ticket: "PAYM-1234",
    description: "Verify payment form renders correctly on staging",
    environment: "staging",
    propertyId: "177070",
    baseUrl: "https://hotels.cloudbeds-stage.com/connect/177070",
    steps: [
      {
        name: "Navigate to payments page",
        status: "pass" as const,
        message: "Page loaded in 2.1s",
        url: "https://hotels.cloudbeds-stage.com/connect/177070#/cloudbeds_payments",
        duration: 2100,
        timestamp: "2026-06-10T14:30:22Z",
      },
      {
        name: "Click Add Payment button",
        status: "pass" as const,
        message: "Payment modal opened",
        duration: 350,
        timestamp: "2026-06-10T14:30:24Z",
      },
      {
        name: "Fill payment form",
        status: "fail" as const,
        message: "Stripe iframe did not load",
        error: "Timeout waiting for Stripe iframe after 10000ms",
        url: "https://hotels.cloudbeds-stage.com/connect/177070#/cloudbeds_payments",
        duration: 10000,
        timestamp: "2026-06-10T14:30:34Z",
      },
      {
        name: "Verify confirmation toast",
        status: "skip" as const,
        message: "Skipped — payment form step failed",
      },
    ],
    consoleErrors: [
      "Uncaught TypeError: Cannot read properties of undefined (reading 'stripe')",
    ],
    consoleWarnings: [
      "Warning: Payment SDK loaded in development mode",
    ],
  };

  it("generates an HTML file in the specified output directory", () => {
    const { reportPath, reportDir } = generateReport(sampleData, { outputDir: testOutputDir });

    expect(existsSync(reportPath)).toBe(true);
    expect(reportPath).toMatch(/test-report\.html$/);
    expect(reportDir).toBe(testOutputDir);
  });

  it("includes the report title in the HTML", () => {
    const { reportPath } = generateReport(sampleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).toContain("PAYM-1234: Test payment form validation");
  });

  it("includes ticket metadata", () => {
    const { reportPath } = generateReport(sampleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).toContain("PAYM-1234");
    expect(html).toContain("staging");
    expect(html).toContain("177070");
  });

  it("includes clickable staging URL", () => {
    const { reportPath } = generateReport(sampleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).toContain('href="https://hotels.cloudbeds-stage.com/connect/177070"');
  });

  it("renders all steps", () => {
    const { reportPath } = generateReport(sampleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).toContain("Navigate to payments page");
    expect(html).toContain("Click Add Payment button");
    expect(html).toContain("Fill payment form");
    expect(html).toContain("Verify confirmation toast");
  });

  it("renders correct pass/fail/skip badges", () => {
    const { reportPath } = generateReport(sampleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    // Count badge occurrences
    const passBadges = (html.match(/step-badge pass/g) || []).length;
    const failBadges = (html.match(/step-badge fail/g) || []).length;
    const skipBadges = (html.match(/step-badge skip/g) || []).length;

    expect(passBadges).toBe(2);
    expect(failBadges).toBe(1);
    expect(skipBadges).toBe(1);
  });

  it("renders summary cards with correct counts", () => {
    const { reportPath } = generateReport(sampleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).toContain('class="summary-card total"');
    expect(html).toContain('class="summary-card pass"');
    expect(html).toContain('class="summary-card fail"');
    expect(html).toContain('class="summary-card skip"');
  });

  it("renders error details", () => {
    const { reportPath } = generateReport(sampleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).toContain("Timeout waiting for Stripe iframe after 10000ms");
    expect(html).toContain("step-error");
  });

  it("renders console errors and warnings", () => {
    const { reportPath } = generateReport(sampleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).toContain("Console Output");
    expect(html).toContain("Cannot read properties of undefined");
    expect(html).toContain("Payment SDK loaded in development mode");
    expect(html).toContain("console-entry error");
    expect(html).toContain("console-entry warning");
  });

  it("renders step URLs as clickable links", () => {
    const { reportPath } = generateReport(sampleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).toContain('href="https://hotels.cloudbeds-stage.com/connect/177070#/cloudbeds_payments"');
  });

  it("renders duration for steps that have it", () => {
    const { reportPath } = generateReport(sampleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).toContain("2.1s");
    expect(html).toContain("350ms");
    expect(html).toContain("10.0s");
  });

  it("escapes HTML entities in user content", () => {
    const xssData = {
      title: 'Test <script>alert("xss")</script>',
      steps: [
        { name: 'Step with <img onerror="alert(1)">', status: "pass" as const },
      ],
    };

    const { reportPath } = generateReport(xssData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).not.toContain("<script>alert");
    expect(html).not.toContain('onerror="alert');
    expect(html).toContain("&lt;script&gt;");
  });

  it("generates valid HTML with no external dependencies", () => {
    const { reportPath } = generateReport(sampleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).toContain("<!DOCTYPE html>");
    expect(html).toContain("<style>");
    expect(html).toContain("</html>");
    // No external CSS/JS references
    expect(html).not.toMatch(/link\s+rel="stylesheet"\s+href="http/);
    expect(html).not.toMatch(/script\s+src="http/);
  });

  it("handles empty steps array", () => {
    const { reportPath } = generateReport(
      { title: "Empty test", steps: [] },
      { outputDir: testOutputDir },
    );
    const html = readFileSync(reportPath, "utf-8");

    expect(html).toContain("Empty test");
    // Summary should show all zeros
    expect(html).toContain('>0<');
  });

  it("omits console section when no errors or warnings", () => {
    const noConsoleData = {
      title: "Clean test",
      steps: [{ name: "Step 1", status: "pass" as const }],
    };

    const { reportPath } = generateReport(noConsoleData, { outputDir: testOutputDir });
    const html = readFileSync(reportPath, "utf-8");

    expect(html).not.toContain("Console Output");
  });

  it("auto-creates output directory if it does not exist", () => {
    const nestedDir = join(testOutputDir, "nested", "deep");
    const { reportPath } = generateReport(sampleData, { outputDir: nestedDir });

    expect(existsSync(reportPath)).toBe(true);

    // Cleanup
    rmSync(nestedDir, { recursive: true, force: true });
  });

  it("creates auto-named output directory when no outputDir given", () => {
    const { reportPath, reportDir } = generateReport({
      title: "Auto dir test",
      ticket: "TEST-999",
      steps: [{ name: "Step 1", status: "pass" as const }],
    });

    expect(existsSync(reportPath)).toBe(true);
    expect(reportDir).toMatch(/\.test-reports\//);
    expect(reportDir).toMatch(/test-999/);

    // Cleanup
    rmSync(reportDir, { recursive: true, force: true });
  });
});
