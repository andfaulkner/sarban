import { describe, it, expect, beforeAll, afterAll } from "vitest";
import {
  mkdtempSync,
  rmSync,
  writeFileSync,
  utimesSync,
} from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const REPO_ROOT = path.resolve(__dirname, "..", "..");
const AGG_SCRIPT = path.join(
  REPO_ROOT,
  "scripts",
  "graft",
  "aggregate-sessions.mjs",
);

async function importAggregate() {
  const mod = await import(AGG_SCRIPT);
  return mod.aggregateSessions as (
    sessions: { mtime: Date; data: Record<string, unknown> }[],
    opts?: { weekly?: boolean },
  ) => {
    rows: {
      date: string;
      sessions: number;
      withGraft: number;
      billed: number;
      saved: number;
      gReads: number;
      sReads: number;
      gTurns: number;
    }[];
    totals: {
      date: string;
      sessions: number;
      withGraft: number;
      billed: number;
      saved: number;
      gReads: number;
      sReads: number;
      gTurns: number;
    };
  };
}

function makeSession(
  date: string,
  overrides: Record<string, unknown> = {},
): { mtime: Date; data: Record<string, unknown> } {
  return {
    mtime: new Date(`${date}T12:00:00`),
    data: {
      graftReads: 0,
      sourceReads: 0,
      savedTokens: 0,
      inputTokensBilled: 0,
      graftTurns: 0,
      ...overrides,
    },
  };
}

describe("aggregateSessions", () => {
  it("groups sessions by date and computes per-day totals", async () => {
    const aggregate = await importAggregate();
    const sessions = [
      makeSession("2026-09-15", {
        graftReads: 5,
        sourceReads: 10,
        savedTokens: 5000,
        inputTokensBilled: 100000,
        graftTurns: 2,
      }),
      makeSession("2026-09-15", {
        graftReads: 0,
        sourceReads: 8,
        savedTokens: 0,
        inputTokensBilled: 50000,
      }),
      makeSession("2026-09-16", {
        graftReads: 3,
        sourceReads: 5,
        savedTokens: 3000,
        inputTokensBilled: 80000,
        graftTurns: 1,
      }),
      makeSession("2026-09-16", {
        graftReads: 0,
        sourceReads: 0,
        savedTokens: 0,
        inputTokensBilled: 20000,
      }),
    ];

    const result = aggregate(sessions);

    expect(result.rows).toHaveLength(2);

    const day1 = result.rows[0];
    expect(day1.date).toBe("2026-09-15");
    expect(day1.sessions).toBe(2);
    expect(day1.withGraft).toBe(1);
    expect(day1.billed).toBe(150000);
    expect(day1.saved).toBe(5000);
    expect(day1.gReads).toBe(5);
    expect(day1.sReads).toBe(18);
    expect(day1.gTurns).toBe(2);

    const day2 = result.rows[1];
    expect(day2.date).toBe("2026-09-16");
    expect(day2.sessions).toBe(2);
    expect(day2.withGraft).toBe(1);
    expect(day2.billed).toBe(100000);
    expect(day2.saved).toBe(3000);
    expect(day2.gReads).toBe(3);
    expect(day2.sReads).toBe(5);
    expect(day2.gTurns).toBe(1);
  });

  it("computes correct totals across all periods", async () => {
    const aggregate = await importAggregate();
    const sessions = [
      makeSession("2026-09-15", {
        graftReads: 5,
        savedTokens: 5000,
        inputTokensBilled: 100000,
      }),
      makeSession("2026-09-16", {
        graftReads: 3,
        savedTokens: 3000,
        inputTokensBilled: 80000,
      }),
    ];

    const result = aggregate(sessions);
    expect(result.totals.date).toBe("TOTAL");
    expect(result.totals.sessions).toBe(2);
    expect(result.totals.withGraft).toBe(2);
    expect(result.totals.billed).toBe(180000);
    expect(result.totals.saved).toBe(8000);
    expect(result.totals.gReads).toBe(8);
  });

  it("groups by ISO week when weekly option is set", async () => {
    const aggregate = await importAggregate();
    const sessions = [
      makeSession("2026-09-14", { inputTokensBilled: 10000 }),
      makeSession("2026-09-15", { inputTokensBilled: 20000 }),
      makeSession("2026-09-21", { inputTokensBilled: 30000 }),
    ];

    const result = aggregate(sessions, { weekly: true });
    expect(result.rows).toHaveLength(2);
    expect(result.rows[0].date).toBe("2026-W38");
    expect(result.rows[0].sessions).toBe(2);
    expect(result.rows[0].billed).toBe(30000);
    expect(result.rows[1].date).toBe("2026-W39");
    expect(result.rows[1].sessions).toBe(1);
    expect(result.rows[1].billed).toBe(30000);
  });

  it("sorts rows chronologically", async () => {
    const aggregate = await importAggregate();
    const sessions = [
      makeSession("2026-09-20", { inputTokensBilled: 1000 }),
      makeSession("2026-09-10", { inputTokensBilled: 2000 }),
      makeSession("2026-09-15", { inputTokensBilled: 3000 }),
    ];

    const result = aggregate(sessions);
    expect(result.rows.map((r) => r.date)).toEqual([
      "2026-09-10",
      "2026-09-15",
      "2026-09-20",
    ]);
  });

  it("counts withGraft only for sessions with graftReads > 0", async () => {
    const aggregate = await importAggregate();
    const sessions = [
      makeSession("2026-09-15", { graftReads: 0, sourceReads: 20 }),
      makeSession("2026-09-15", { graftReads: 0, sourceReads: 15 }),
      makeSession("2026-09-15", { graftReads: 1, sourceReads: 5 }),
    ];

    const result = aggregate(sessions);
    expect(result.rows[0].withGraft).toBe(1);
    expect(result.rows[0].sessions).toBe(3);
  });

  it("handles empty input", async () => {
    const aggregate = await importAggregate();
    const result = aggregate([]);
    expect(result.rows).toEqual([]);
    expect(result.totals.sessions).toBe(0);
  });

  it("handles sessions with missing fields gracefully", async () => {
    const aggregate = await importAggregate();
    const sessions = [
      { mtime: new Date("2026-09-15T12:00:00"), data: {} },
      {
        mtime: new Date("2026-09-15T12:00:00"),
        data: { graftReads: 2, savedTokens: 1000 },
      },
    ];

    const result = aggregate(sessions);
    expect(result.rows[0].sessions).toBe(2);
    expect(result.rows[0].withGraft).toBe(1);
    expect(result.rows[0].saved).toBe(1000);
  });
});

describe("savings --trend CLI integration", () => {
  let fixtureDir: string;

  beforeAll(() => {
    fixtureDir = mkdtempSync(path.join(tmpdir(), "graft-trend-"));

    const sessions = [
      {
        id: "aaa",
        date: "2026-09-15",
        data: {
          graftReads: 5,
          sourceReads: 10,
          savedTokens: 5000,
          inputTokensBilled: 100000,
          graftTurns: 2,
        },
      },
      {
        id: "bbb",
        date: "2026-09-15",
        data: {
          graftReads: 0,
          sourceReads: 8,
          savedTokens: 0,
          inputTokensBilled: 50000,
        },
      },
      {
        id: "ccc",
        date: "2026-09-16",
        data: {
          graftReads: 3,
          sourceReads: 5,
          savedTokens: 3000,
          inputTokensBilled: 80000,
          graftTurns: 1,
        },
      },
    ];

    for (const s of sessions) {
      const fp = path.join(fixtureDir, `${s.id}.json`);
      writeFileSync(fp, JSON.stringify(s.data));
      const mtime = new Date(`${s.date}T12:00:00`);
      utimesSync(fp, mtime, mtime);
    }
  });

  afterAll(() => rmSync(fixtureDir, { recursive: true, force: true }));

  it("prints per-day rows with correct values", async () => {
    const { spawnSync } = await import("node:child_process");
    const { stdout } = spawnSync("node", [AGG_SCRIPT, fixtureDir], {
      encoding: "utf-8",
    });

    expect(stdout).toContain("2026-09-15");
    expect(stdout).toContain("2026-09-16");
    expect(stdout).toContain("1/2 (50%)");
    expect(stdout).toContain("1/1 (100%)");
    expect(stdout).toContain("TOTAL");
    expect(stdout).toContain("Caveats:");
  });

  it("prints weekly rows when --weekly is passed", async () => {
    const { spawnSync } = await import("node:child_process");
    const { stdout } = spawnSync(
      "node",
      [AGG_SCRIPT, fixtureDir, "--weekly"],
      { encoding: "utf-8" },
    );

    expect(stdout).toMatch(/2026-W38/);
    expect(stdout).toContain("TOTAL");
  });
});
