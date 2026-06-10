#!/usr/bin/env node
/**
 * Test report generator — populates the HTML template with JSON test results.
 *
 * Input: JSON on stdin or via --input flag (file path).
 *
 * Expected JSON schema:
 *   {
 *     title: string,
 *     ticket?: string,           // e.g., "PAYM-1234"
 *     description?: string,
 *     environment?: string,      // "staging" | "production"
 *     propertyId?: string,
 *     baseUrl?: string,          // e.g., "https://hotels.cloudbeds-stage.com/connect/177070"
 *     steps: [
 *       {
 *         name: string,
 *         status: "pass" | "fail" | "skip" | "info",
 *         message?: string,
 *         url?: string,
 *         error?: string,
 *         screenshot?: string,   // file path to screenshot image
 *         duration?: number,     // ms
 *         timestamp?: string,    // ISO 8601
 *       }
 *     ],
 *     consoleErrors?: string[],
 *     consoleWarnings?: string[],
 *   }
 *
 * Usage:
 *   echo '{ ... }' | node scripts/testing/generate-report.js
 *   node scripts/testing/generate-report.js --input results.json
 *   node scripts/testing/generate-report.js --input results.json --output-dir .test-reports/custom/
 *   node scripts/testing/generate-report.js --input results.json --no-open
 *
 * Output: writes test-report.html to .test-reports/[date]-[time]-[ticket]-[desc]/ and opens it.
 */

import { parseArgs } from "node:util";
import { readFileSync, writeFileSync, existsSync, mkdirSync, readdirSync, copyFileSync } from "node:fs";
import { execSync } from "node:child_process";
import { dirname, join, basename, resolve, relative } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));

const { values: args } = parseArgs({
  options: {
    input: { type: "string" },
    "output-dir": { type: "string" },
    "no-open": { type: "boolean", default: false },
    help: { type: "boolean", default: false },
  },
  strict: false,
});

if (args.help) {
  process.stderr.write(`
generate-report — Generate HTML test report from JSON results

Usage:
  echo '{ ... }' | node scripts/testing/generate-report.js
  node scripts/testing/generate-report.js --input results.json

Options:
  --input FILE      Read JSON from file instead of stdin
  --output-dir DIR  Custom output directory (default: .test-reports/[auto]/)
  --no-open         Don't auto-open the report in browser
`);
  process.exit(0);
}

function escapeHtml(str) {
  if (!str) return "";
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function slugify(str) {
  return str.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60);
}

function formatDuration(ms) {
  if (!ms && ms !== 0) return "";
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

function buildMetaItems(data) {
  const items = [];
  if (data.ticket) items.push(`<span>Ticket: <strong>${escapeHtml(data.ticket)}</strong></span>`);
  if (data.environment) items.push(`<span>Environment: <strong>${escapeHtml(data.environment)}</strong></span>`);
  if (data.propertyId) items.push(`<span>Property: <strong>${escapeHtml(data.propertyId)}</strong></span>`);
  if (data.baseUrl) items.push(`<span>URL: <a href="${escapeHtml(data.baseUrl)}" target="_blank">${escapeHtml(data.baseUrl)}</a></span>`);
  if (data.description) items.push(`<span>${escapeHtml(data.description)}</span>`);
  return items.join("\n      ");
}

function buildSummaryCards(steps) {
  const pass = steps.filter((s) => s.status === "pass").length;
  const fail = steps.filter((s) => s.status === "fail").length;
  const skip = steps.filter((s) => s.status === "skip").length;
  const total = steps.length;

  return `
    <div class="summary-card total"><div class="count">${total}</div><div class="label">Total</div></div>
    <div class="summary-card pass"><div class="count">${pass}</div><div class="label">Passed</div></div>
    <div class="summary-card fail"><div class="count">${fail}</div><div class="label">Failed</div></div>
    <div class="summary-card skip"><div class="count">${skip}</div><div class="label">Skipped</div></div>
  `.trim();
}

function buildScreenshotHtml(step, reportDir) {
  if (!step.screenshot) return "";
  const screenshotPath = step.screenshot;

  let imgSrc;
  if (existsSync(screenshotPath)) {
    const ext = screenshotPath.endsWith(".png") ? "png" : "jpeg";
    const data = readFileSync(screenshotPath);
    imgSrc = `data:image/${ext};base64,${data.toString("base64")}`;
  } else {
    const relPath = relative(reportDir, screenshotPath);
    imgSrc = relPath;
  }

  return `
      <figure class="step-screenshot">
        <img src="${imgSrc}" alt="${escapeHtml(step.name)} screenshot" loading="lazy">
        <figcaption>${escapeHtml(basename(screenshotPath))}</figcaption>
      </figure>`;
}

function buildStepItems(steps, reportDir) {
  return steps.map((step, i) => {
    const status = step.status || "info";
    const badgeLabel = { pass: "✓", fail: "✗", skip: "–", info: "i" }[status] || "?";
    const collapsed = status === "pass" ? " collapsed" : "";

    let bodyParts = [];
    if (step.message) bodyParts.push(`<div class="step-message">${escapeHtml(step.message)}</div>`);
    if (step.url) bodyParts.push(`<div class="step-url"><a href="${escapeHtml(step.url)}" target="_blank">${escapeHtml(step.url)}</a></div>`);
    if (step.error) bodyParts.push(`<div class="step-error">${escapeHtml(step.error)}</div>`);
    bodyParts.push(buildScreenshotHtml(step, reportDir));

    return `
    <div class="step">
      <div class="step-header">
        <span class="step-badge ${status}">${badgeLabel}</span>
        <span class="step-name">${escapeHtml(step.name)}</span>
        ${step.duration != null ? `<span class="step-duration">${formatDuration(step.duration)}</span>` : ""}
        ${step.timestamp ? `<span class="step-timestamp">${escapeHtml(step.timestamp)}</span>` : ""}
      </div>
      <div class="step-body${collapsed}">
        ${bodyParts.filter(Boolean).join("\n        ")}
      </div>
    </div>`;
  }).join("\n");
}

function buildConsoleSection(data) {
  const errors = data.consoleErrors || [];
  const warnings = data.consoleWarnings || [];
  if (errors.length === 0 && warnings.length === 0) return "";

  const entries = [
    ...errors.map((e) => `<div class="console-entry error">${escapeHtml(e)}</div>`),
    ...warnings.map((w) => `<div class="console-entry warning">${escapeHtml(w)}</div>`),
  ];

  return `
  <div class="console-section">
    <h2>Console Output</h2>
    ${entries.join("\n    ")}
  </div>`;
}

export function generateReport(data, opts = {}) {
  const template = readFileSync(join(__dirname, "report-template.html"), "utf-8");

  const now = new Date();
  const dateStr = now.toISOString().slice(0, 10);
  const timeStr = now.toISOString().slice(11, 19).replace(/:/g, "");
  const ticketSlug = data.ticket ? slugify(data.ticket) : "";
  const descSlug = slugify(data.title || "test-report");
  const folderName = [dateStr, timeStr, ticketSlug, descSlug].filter(Boolean).join("-");

  const workspaceRoot = join(__dirname, "..", "..");
  const reportDir = opts.outputDir || join(workspaceRoot, ".test-reports", folderName);
  if (!existsSync(reportDir)) mkdirSync(reportDir, { recursive: true });

  const steps = data.steps || [];
  const title = data.title || data.ticket || "Test Report";

  const html = template
    .replace(/\{\{REPORT_TITLE\}\}/g, escapeHtml(title))
    .replace("{{META_ITEMS}}", buildMetaItems(data))
    .replace("{{SUMMARY_CARDS}}", buildSummaryCards(steps))
    .replace("{{STEP_ITEMS}}", buildStepItems(steps, reportDir))
    .replace("{{CONSOLE_SECTION}}", buildConsoleSection(data))
    .replace("{{GENERATED_AT}}", escapeHtml(now.toISOString()));

  const reportPath = join(reportDir, "test-report.html");
  writeFileSync(reportPath, html, "utf-8");

  return { reportPath, reportDir };
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/generate-report.js")
);

if (isDirectRun) {
  let jsonStr;
  if (args.input) {
    jsonStr = readFileSync(resolve(args.input), "utf-8");
  } else {
    jsonStr = readFileSync("/dev/stdin", "utf-8");
  }

  let data;
  try {
    data = JSON.parse(jsonStr);
  } catch (e) {
    process.stderr.write(`Error parsing JSON: ${e.message}\n`);
    process.exit(1);
  }

  const { reportPath, reportDir } = generateReport(data, {
    outputDir: args["output-dir"],
  });

  process.stderr.write(`Report: ${reportPath}\n`);
  process.stdout.write(JSON.stringify({ reportPath, reportDir }, null, 2) + "\n");

  if (!args["no-open"]) {
    try {
      execSync(`open "${reportPath}"`, { timeout: 5000 });
    } catch { /* non-fatal */ }
  }
}
