#!/usr/bin/env node
/**
 * Aggregates graft session files by day or week for trend analysis.
 *
 * Usage:
 *   node aggregate-sessions.mjs <dir> [<dir>...] [--weekly]
 *
 * Reads every *.json in each <dir>, groups by file mtime date, and prints a
 * table with per-period totals: sessions, sessions that used graft, billed
 * tokens, saved tokens, savings %, graft reads, source reads, and graft turns.
 *
 * Exported for testing: aggregateSessions(files) returns structured data.
 */

import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, basename } from "node:path";

/**
 * @typedef {{ date: string, sessions: number, withGraft: number, billed: number, saved: number, gReads: number, sReads: number, gTurns: number }} PeriodRow
 * @typedef {{ rows: PeriodRow[], totals: PeriodRow }} AggregateResult
 */

/**
 * Reads and parses a session JSON, attaching the file's mtime.
 * @param {string} filePath
 * @returns {{ mtime: Date, data: Record<string, unknown> } | null}
 */
function readSession(filePath) {
  try {
    const stat = statSync(filePath);
    const raw = readFileSync(filePath, "utf-8");
    const data = JSON.parse(raw);
    return { mtime: stat.mtime, data };
  } catch {
    return null;
  }
}

/**
 * @param {Date} d
 * @returns {string} ISO week string like "2026-W38"
 */
function isoWeek(d) {
  const date = new Date(d.getTime());
  date.setHours(0, 0, 0, 0);
  date.setDate(date.getDate() + 3 - ((date.getDay() + 6) % 7));
  const jan4 = new Date(date.getFullYear(), 0, 4);
  const week = Math.round(
    ((date.getTime() - jan4.getTime()) / 86400000 -
      3 +
      ((jan4.getDay() + 6) % 7)) /
      7 +
      1,
  );
  return `${date.getFullYear()}-W${String(week).padStart(2, "0")}`;
}

/**
 * Aggregates session entries into per-period rows.
 * @param {{ mtime: Date, data: Record<string, unknown> }[]} sessions
 * @param {{ weekly?: boolean }} [opts]
 * @returns {AggregateResult}
 */
export function aggregateSessions(sessions, opts = {}) {
  /** @type {Map<string, PeriodRow>} */
  const groups = new Map();

  for (const { mtime, data } of sessions) {
    const key = opts.weekly
      ? isoWeek(mtime)
      : mtime.toISOString().slice(0, 10);
    const gReads = Number(data.graftReads) || 0;
    const sReads = Number(data.sourceReads) || 0;
    const saved = Number(data.savedTokens) || 0;
    const billed = Number(data.inputTokensBilled) || 0;
    const gTurns = Number(data.graftTurns) || 0;

    let row = groups.get(key);
    if (!row) {
      row = {
        date: key,
        sessions: 0,
        withGraft: 0,
        billed: 0,
        saved: 0,
        gReads: 0,
        sReads: 0,
        gTurns: 0,
      };
      groups.set(key, row);
    }

    row.sessions++;
    if (gReads > 0) row.withGraft++;
    row.billed += billed;
    row.saved += saved;
    row.gReads += gReads;
    row.sReads += sReads;
    row.gTurns += gTurns;
  }

  const rows = [...groups.values()].sort((a, b) =>
    a.date.localeCompare(b.date),
  );

  const totals = rows.reduce(
    (t, r) => {
      t.sessions += r.sessions;
      t.withGraft += r.withGraft;
      t.billed += r.billed;
      t.saved += r.saved;
      t.gReads += r.gReads;
      t.sReads += r.sReads;
      t.gTurns += r.gTurns;
      return t;
    },
    {
      date: "TOTAL",
      sessions: 0,
      withGraft: 0,
      billed: 0,
      saved: 0,
      gReads: 0,
      sReads: 0,
      gTurns: 0,
    },
  );

  return { rows, totals };
}

function pct(saved, billed) {
  const denom = billed + saved;
  return denom > 0 ? ((saved / denom) * 100).toFixed(1) : "0.0";
}

function fmtNum(n) {
  return n.toLocaleString("en-US");
}

/**
 * @param {AggregateResult} result
 */
function printTable(result) {
  const { rows, totals } = result;

  const SEP = "─".repeat(100);
  const HDR = [
    "Date",
    "Sessions",
    "w/Graft",
    "Billed",
    "Saved",
    "%",
    "gReads",
    "sReads",
    "gTurns",
  ];

  const fmt = (row) => {
    const adoptPct =
      row.sessions > 0
        ? `${row.withGraft}/${row.sessions} (${Math.round((row.withGraft / row.sessions) * 100)}%)`
        : "0/0";
    return [
      row.date.padEnd(12),
      String(row.sessions).padStart(8),
      adoptPct.padStart(10),
      fmtNum(row.billed).padStart(14),
      fmtNum(row.saved).padStart(10),
      (pct(row.saved, row.billed) + "%").padStart(6),
      String(row.gReads).padStart(7),
      String(row.sReads).padStart(7),
      String(row.gTurns).padStart(7),
    ].join(" ");
  };

  const hdrLine = HDR.map((h, i) => {
    const widths = [12, 8, 10, 14, 10, 6, 7, 7, 7];
    return i === 0 ? h.padEnd(widths[i]) : h.padStart(widths[i]);
  }).join(" ");
  console.log(`\x1b[1m${hdrLine}\x1b[0m`);
  console.log(SEP);
  for (const row of rows) console.log(fmt(row));
  console.log(SEP);
  console.log(`\x1b[1m${fmt(totals)}\x1b[0m`);

  console.log(`
Caveats:
  Saved is graft's own estimate (file-size baseline minus pack size, ~4 chars/token).
  Billed includes prompt-cache reads, so % against it is a floor.
  MCP graft_find_code calls add 0 to Saved (upstream formats without the header).
  Dates are file mtime (last session update), not session start.
  w/Graft counts sessions with at least 1 graft read; gTurns counts turns with a header.`);
}

// CLI entry point
if (
  process.argv[1] &&
  (process.argv[1].endsWith("aggregate-sessions.mjs") ||
    process.argv[1].endsWith("aggregate-sessions"))
) {
  const args = process.argv.slice(2);
  const weekly = args.includes("--weekly");
  const dirs = args.filter((a) => !a.startsWith("--"));

  if (dirs.length === 0) {
    console.error(
      "Usage: aggregate-sessions.mjs <session-dir> [<dir>...] [--weekly]",
    );
    process.exit(1);
  }

  const seen = new Set();
  const sessions = [];

  for (const dir of dirs) {
    let files;
    try {
      files = readdirSync(dir).filter((f) => f.endsWith(".json"));
    } catch {
      continue;
    }
    for (const f of files) {
      const sid = basename(f, ".json");
      if (seen.has(sid)) continue;
      seen.add(sid);
      const s = readSession(join(dir, f));
      if (s) sessions.push(s);
    }
  }

  if (sessions.length === 0) {
    console.log("No session data yet.");
    process.exit(0);
  }

  printTable(aggregateSessions(sessions, { weekly }));
}
