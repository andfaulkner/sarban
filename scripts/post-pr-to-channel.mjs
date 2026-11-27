#!/usr/bin/env node
/**
 * Post a PR review request to a Slack channel in a fixed, easy-to-scan format.
 *
 * Interactive TUI for multi-selecting reviewers from coworkers-common.md.
 * Supports search, favourites (starred reviewers float to top), and
 * multi-toggle selection. Formats the message, copies it
 * to clipboard, and opens the channel.
 *
 * Usage:
 *   ./sb post-pr <PR_URL>
 *   ./sb post-pr                     (prompts for URL)
 *
 * Channel config comes from .env:
 *   SLACK_WORKSPACE_URL=https://my-workspace.slack.com
 *   SLACK_PR_CHANNELS=my_team|C0123456789,other_team|C0987654321   (first is the default)
 */

import { parseArgs } from "node:util";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import { createInterface } from "node:readline";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const WORKSPACE = join(__dirname, "..");

const COWORKERS_FILE = join(WORKSPACE, ".claude", "coworkers-common.md");
const SETUP_SCRIPT = join(WORKSPACE, "scripts", "setup", "setup-coworkers.sh");
const FAVOURITES_FILE = join(WORKSPACE, "tmp", ".favourite-reviewers");
const ENV_FILE = join(WORKSPACE, ".env");

// name -> Slack channel ID, parsed from SLACK_PR_CHANNELS in .env ("name|ID,name|ID")
function parseChannels(raw) {
  const out = [];
  for (const part of (raw || "").split(",")) {
    const [name, id] = part.trim().split("|");
    if (name) out.push({ name: name.trim(), id: (id || "").trim() });
  }
  return out;
}

const isTTY = process.stderr.isTTY;
const B = isTTY ? "\x1b[1m" : "";
const D = isTTY ? "\x1b[2m" : "";
const C = isTTY ? "\x1b[36m" : "";
const G = isTTY ? "\x1b[32m" : "";
const R = isTTY ? "\x1b[31m" : "";
const Y = isTTY ? "\x1b[33m" : "";
const X = isTTY ? "\x1b[0m" : "";

const { values: args, positionals } = parseArgs({
  options: {
    channel: { type: "string", default: "" },
    all: { type: "boolean", default: false },
    reviewers: { type: "string", default: "" },
    "no-open": { type: "boolean", default: false },
    "early-feedback": { type: "boolean", default: false },
    info: { type: "string", default: "" },
    help: { type: "boolean", default: false },
  },
  allowPositionals: true,
  strict: false,
});

if (args.help) {
  process.stderr.write(`
${B}post-pr${X} — Post a PR review request to a Slack channel

${B}Usage:${X}
  ./sb post-pr <PR_URL> [options]

${B}Options:${X}
  --channel NAME        Slack channel (default: first entry of SLACK_PR_CHANNELS in .env)
  --all                 Tag everyone (skip reviewer selection)
  --reviewers "A,B"     Comma-separated reviewer names (skip TUI)
  --info "text"         Additional info (skip prompt)
  --early-feedback      Mark as early feedback request
  --no-open             Don't open Slack after copying
  --help                Show this help

${B}Interactive controls:${X}
  ↑/↓       Navigate          Space    Toggle selection
  Tab        Toggle ★ favourite   a     Select/deselect all
  Enter      Confirm             Esc    Cancel
  Type       Filter by name
`);
  process.exit(0);
}

// ── Helpers ─────────────────────────────────────────────────────────────────

function readEnv() {
  const env = {};
  if (!existsSync(ENV_FILE)) return env;
  for (const line of readFileSync(ENV_FILE, "utf-8").split("\n")) {
    const m = line.match(/^([A-Za-z_][A-Za-z0-9_]*)=(.*)/);
    if (m) env[m[1]] = m[2];
  }
  return env;
}

function parseCoworkers() {
  if (!existsSync(COWORKERS_FILE)) {
    process.stderr.write(`${Y}⚠  coworkers-common.md not found — generating...${X}\n`);
    try { execSync(SETUP_SCRIPT, { stdio: "inherit" }); } catch {
      process.stderr.write(`${R}✗  Failed to generate coworkers file${X}\n`);
      process.exit(1);
    }
  }

  const content = readFileSync(COWORKERS_FILE, "utf-8");

  if (!content.includes("- Slack:")) {
    process.stderr.write(`${Y}⚠  coworkers-common.md missing enrichment — populating...${X}\n`);
    try { execSync(`${SETUP_SCRIPT} --populate`, { stdio: "inherit" }); } catch { /* */ }
  }

  const people = [];
  let cur = null;

  for (const line of content.split("\n")) {
    if (!line.trim() || line.startsWith("#")) continue;

    const nm = line.match(/^-?\s*([A-Za-z].+):$/);
    if (nm) {
      cur = { name: nm[1].trim(), slack: "", slackId: "", github: "", email: "", jira: "", squad: false };
      people.push(cur);
      continue;
    }

    if (cur) {
      const fm = line.match(/^\s+- ([^:]+):\s*(.*)/);
      if (fm) {
        const [, k, v] = fm;
        const val = v.trim();
        switch (k.trim()) {
          case "Slack":            cur.slack = val; break;
          case "Slack ID":         cur.slackId = val; break;
          case "GitHub":           cur.github = val; break;
          case "Email":            cur.email = val; break;
          case "Jira public name": cur.jira = val; break;
          case "Same squad":       cur.squad = val === "true"; break;
        }
      }
    }
  }
  return people;
}

function loadFavourites() {
  try {
    if (!existsSync(FAVOURITES_FILE)) return new Set();
    return new Set(readFileSync(FAVOURITES_FILE, "utf-8").split("\n").map(l => l.trim()).filter(Boolean));
  } catch { return new Set(); }
}

function saveFavourites(f) {
  const dir = dirname(FAVOURITES_FILE);
  if (!existsSync(dir)) mkdirSync(dir, { recursive: true });
  writeFileSync(FAVOURITES_FILE, [...f].join("\n") + "\n");
}

function sortWithFavourites(people, favs) {
  return [...people.filter(p => favs.has(p.name)), ...people.filter(p => !favs.has(p.name))];
}

function fuzzyMatch(text, q) { return !q || text.toLowerCase().includes(q.toLowerCase()); }

function filterPeople(people, q) {
  return q ? people.filter(p => fuzzyMatch(`${p.name} ${p.slack} ${p.github} ${p.email}`, q)) : people;
}

function fetchPrInfo(url) {
  try {
    return JSON.parse(execSync(`gh pr view "${url}" --json title,headRepository 2>/dev/null`, { encoding: "utf-8", timeout: 10000 }));
  } catch { return null; }
}

function copyToClipboard(text) {
  try { execSync("pbcopy", { input: text }); return true; }
  catch { try { execSync("xclip -selection clipboard", { input: text }); return true; } catch { return false; } }
}

function prompt(label) {
  return new Promise(resolve => {
    const rl = createInterface({ input: process.stdin, output: process.stderr });
    rl.question(label, answer => { rl.close(); resolve(answer.trim()); });
  });
}

// ── TUI reviewer selector ───────────────────────────────────────────────────

function interactiveReviewerSelector(allPeople, ownName) {
  return new Promise((resolve, reject) => {
    if (!process.stdin.isTTY) { reject(new Error("Interactive mode requires a terminal")); return; }

    const favourites = loadFavourites();
    const selected = new Set();
    let searchText = "";
    let filtered = sortWithFavourites(allPeople, favourites);
    let cursor = 0, scrollOffset = 0;

    const STAR = isTTY ? "\x1b[33m★\x1b[0m" : "*";
    const CHECK = isTTY ? "\x1b[32m✓\x1b[0m" : "x";

    function refilter() {
      filtered = filterPeople(sortWithFavourites(allPeople, favourites), searchText);
      if (cursor >= filtered.length) cursor = Math.max(0, filtered.length - 1);
      adjustScroll();
    }

    function adjustScroll() {
      const vis = (process.stderr.rows || 24) - 8;
      if (cursor < scrollOffset) scrollOffset = cursor;
      if (cursor >= scrollOffset + vis) scrollOffset = cursor - vis + 1;
      if (scrollOffset < 0) scrollOffset = 0;
    }

    function draw() {
      const rows = process.stderr.rows || 24;
      const vis = Math.max(1, rows - 8);

      process.stderr.write("\x1b[H\x1b[2J");
      process.stderr.write(`\n${B}Select reviewers${X}`);
      if (selected.size > 0) process.stderr.write(` ${G}(${selected.size} selected)${X}`);
      if (filtered.length !== allPeople.length) process.stderr.write(` ${D}[${filtered.length}/${allPeople.length}]${X}`);
      process.stderr.write("\n");

      process.stderr.write(searchText ? `  ${D}Search:${X} ${searchText}\n` : `  ${D}Type to search...${X}\n`);

      const end = Math.min(scrollOffset + vis, filtered.length);
      for (let i = scrollOffset; i < end; i++) {
        const p = filtered[i];
        const isFav = favourites.has(p.name);
        const isSel = selected.has(p.name);
        const isOwn = p.name === ownName;
        const star = isFav ? STAR : " ";
        const check = isSel ? CHECK : " ";
        const nm = p.name.length > 28 ? p.name.slice(0, 25) + "..." : p.name.padEnd(28);
        const slack = p.slack && p.slack !== "unknown" ? `${D}@${p.slack}${X}` : "";
        const ext = p.squad ? "" : ` ${D}(ext)${X}`;

        if (i === cursor) {
          process.stderr.write(`  ${C}${B}▸${X} [${check}] ${star} ${C}${B}${nm}${X} ${slack}${ext}\n`);
        } else if (isOwn) {
          process.stderr.write(`    [${check}] ${star} ${D}${nm} (you)${X}\n`);
        } else {
          process.stderr.write(`    [${check}] ${star} ${nm} ${slack}${ext}\n`);
        }
      }
      for (let i = end - scrollOffset; i < vis; i++) process.stderr.write("\n");
      process.stderr.write(`\n  ${D}Space Select  Tab ★Favourite  Enter Confirm  a All  Esc Quit  Type to search${X}`);
    }

    process.stderr.write("\x1b[?1049h\x1b[?25l");
    process.stdin.setRawMode(true);
    process.stdin.resume();
    process.stdin.setEncoding("utf-8");

    function cleanup() {
      process.stderr.write("\x1b[?25h\x1b[?1049l");
      try { process.stdin.setRawMode(false); } catch {}
      process.stdin.pause();
      process.stdin.removeListener("data", onKey);
    }

    function onKey(data) {
      if (data === "\x1b[A") { cursor = Math.max(0, cursor - 1); adjustScroll(); }
      else if (data === "\x1b[B") { cursor = Math.min(filtered.length - 1, cursor + 1); adjustScroll(); }
      else if (data === " ") {
        if (filtered.length === 0) return;
        const p = filtered[cursor];
        selected.has(p.name) ? selected.delete(p.name) : selected.add(p.name);
      }
      else if (data === "\r") {
        cleanup();
        if (selected.size === 0) { reject(new Error("No reviewers selected")); return; }
        resolve(allPeople.filter(p => selected.has(p.name)));
        return;
      }
      else if (data === "\x1b" || data === "\x03") { cleanup(); reject(new Error("Cancelled")); return; }
      else if (data === "\t") {
        if (filtered.length === 0) return;
        const p = filtered[cursor];
        favourites.has(p.name) ? favourites.delete(p.name) : favourites.add(p.name);
        saveFavourites(favourites);
        refilter();
      }
      else if (data === "a" && !searchText) {
        const pool = filtered.filter(p => p.name !== ownName);
        const allSel = pool.every(p => selected.has(p.name));
        pool.forEach(p => allSel ? selected.delete(p.name) : selected.add(p.name));
      }
      else if (data === "\x7f" || data === "\b") { if (searchText.length > 0) { searchText = searchText.slice(0, -1); refilter(); } }
      else if (data.length === 1 && data >= " " && (data !== "a" || searchText)) { searchText += data; refilter(); }
      draw();
    }

    process.stdin.on("data", onKey);
    draw();
  });
}

// ── Format the Slack message ────────────────────────────────────────────────

function formatWorkflowMessage(prUrl, reviewers, requestedBy, additionalInfo, earlyFeedback) {
  const reviewerMentions = reviewers
    .map(p => p.slackId && p.slackId !== "unknown" ? `<@${p.slackId}>` : `@${p.slack || p.name}`)
    .join(", ");

  const requesterMention = requestedBy.slackId && requestedBy.slackId !== "unknown"
    ? `<@${requestedBy.slackId}>`
    : `@${requestedBy.slack || requestedBy.name}`;

  let msg = `:point_right: *PR link* ${prUrl}\n`;
  msg += `:mag_right: *Reviewers* ${reviewerMentions}\n`;
  msg += `:technologist: *Requested by* ${requesterMention}\n`;
  msg += `:noted: *Additional info* ${additionalInfo || ""}`;

  if (earlyFeedback) {
    msg += `\n:eyes: *Early feedback request*`;
  }

  return msg;
}

function formatDisplayMessage(prUrl, reviewers, requestedBy, additionalInfo, earlyFeedback) {
  const reviewerNames = reviewers.map(p => p.name).join(", ");
  const lines = [
    `👉 PR link: ${prUrl}`,
    `🔍 Reviewers: ${reviewerNames}`,
    `🧑‍💻 Requested by: ${requestedBy.name}`,
  ];
  if (additionalInfo) lines.push(`📝 Additional info: ${additionalInfo}`);
  if (earlyFeedback) lines.push(`👀 Early feedback request`);
  return lines.join("\n");
}

// ── Main ────────────────────────────────────────────────────────────────────

async function main() {
  let prUrl = positionals[0] || "";

  if (!prUrl) {
    prUrl = await prompt(`\n${B}Link to the PR?${X} `);
  }
  if (!prUrl) { process.stderr.write(`${R}✗  PR URL is required${X}\n`); process.exit(1); }
  if (!prUrl.startsWith("http")) { process.stderr.write(`${R}✗  Invalid URL: ${prUrl}${X}\n`); process.exit(1); }

  const env = readEnv();
  const ownName = env.full_name || "";
  const channels = parseChannels(env.SLACK_PR_CHANNELS?.replace(/^['"]|['"]$/g, ""));
  const channelName = args.channel || channels[0]?.name || "";
  if (!channelName) {
    process.stderr.write(`${R}✗  No Slack channel configured. Pass --channel NAME or set SLACK_PR_CHANNELS in .env${X}\n`);
    process.exit(1);
  }
  const workspaceUrl = (env.SLACK_WORKSPACE_URL || "").replace(/^['"]|['"]$/g, "").replace(/\/$/, "");
  if (!workspaceUrl) process.stderr.write(`${Y}⚠${X} SLACK_WORKSPACE_URL is not set in .env — the channel link may not open\n`);
  const channelId = channels.find(c => c.name === channelName)?.id || channelName;
  const channelUrl = `${workspaceUrl || "https://app.slack.com"}/archives/${channelId}`;

  const people = parseCoworkers();
  if (people.length === 0) { process.stderr.write(`${R}✗  No people found in coworkers-common.md${X}\n`); process.exit(1); }

  const ownPerson = people.find(p => p.name === ownName) || { name: ownName, slack: env.email?.split("@")[0] || "", slackId: "", github: env.github_username || "" };

  let chosen;
  if (args.all) {
    chosen = people.filter(p => p.name !== ownName);
  } else if (args.reviewers) {
    const names = args.reviewers.split(",").map(n => n.trim().toLowerCase());
    chosen = people.filter(p => names.some(n =>
      p.name.toLowerCase().includes(n) || p.slack?.toLowerCase().includes(n)
    ));
    if (chosen.length === 0) {
      process.stderr.write(`${R}✗  No matching reviewers for: ${args.reviewers}${X}\n`);
      process.exit(1);
    }
  } else if (!process.stdin.isTTY) {
    process.stderr.write(`${R}✗  No terminal available. Use --reviewers "Name1,Name2" or --all${X}\n`);
    process.exit(1);
  } else {
    try {
      chosen = await interactiveReviewerSelector(people, ownName);
    } catch (e) {
      process.stderr.write(`\n${Y}${e.message}${X}\n`);
      process.exit(0);
    }
  }

  const nonInteractive = !process.stdin.isTTY || args.all || !!args.reviewers;

  let additionalInfo = args.info;
  if (!additionalInfo && !nonInteractive) {
    additionalInfo = await prompt(`\n${B}Additional info${X} ${D}(optional, Enter to skip):${X} `);
  }

  let earlyFeedback = args["early-feedback"];
  if (!earlyFeedback && !nonInteractive) {
    const ef = await prompt(`${B}Early feedback?${X} ${D}[y/N]:${X} `);
    earlyFeedback = /^[Yy]/.test(ef);
  }

  process.stderr.write(`\n${D}Fetching PR info...${X}\n`);
  const prInfo = fetchPrInfo(prUrl);
  if (prInfo?.title) {
    process.stderr.write(`${G}✓${X} ${prInfo.title} ${D}(${prInfo.headRepository?.name || ""})${X}\n`);
  }

  const displayMessage = formatDisplayMessage(prUrl, chosen, ownPerson, additionalInfo, earlyFeedback);

  process.stderr.write(`\n${B}Preview:${X}\n`);
  process.stderr.write(`${D}${"─".repeat(60)}${X}\n`);
  process.stderr.write(`${displayMessage}\n`);
  process.stderr.write(`${D}${"─".repeat(60)}${X}\n\n`);

  // Output structured JSON to stdout for the Claude Code skill to consume
  const output = {
    pr_url: prUrl,
    reviewers: chosen.map(p => ({ name: p.name, slack: p.slack, slackId: p.slackId })),
    requested_by: { name: ownPerson.name, slack: ownPerson.slack, slackId: ownPerson.slackId },
    additional_info: additionalInfo || "",
    early_feedback: earlyFeedback || false,
    channel: channelName,
    channel_url: channelUrl,
  };
  console.log(JSON.stringify(output));

  // Copy workflow-formatted message to clipboard and open Slack
  const slackMessage = formatWorkflowMessage(prUrl, chosen, ownPerson, additionalInfo, earlyFeedback);
  if (copyToClipboard(slackMessage)) {
    process.stderr.write(`${G}✓${X} Copied to clipboard\n`);
  }

  if (!args["no-open"]) {
    process.stderr.write(`${C}ℹ${X} Opening #${channelName}...\n`);
    try { execSync(`open "${channelUrl}" 2>/dev/null`); } catch {}
    process.stderr.write(`\n  ${D}Paste the message into the channel,${X}\n`);
    process.stderr.write(`  ${D}or invoke${X} /post-pr-to-channel ${D}in Claude Code to automate it.${X}\n`);
  }

  process.stderr.write(`\n${G}✓${X} ${chosen.length} reviewers: ${chosen.map(p => p.name).join(", ")}\n`);
}

main().catch(e => { process.stderr.write(`${R}✗  ${e.message}${X}\n`); process.exit(1); });
