import { describe, it, expect } from "vitest";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import {
  isPRInWindow,
  isCommitInWindow,
  classifyPR,
  isJiraTicketEligible,
  filterPRsByCreationDate,
  filterCommitsByAuthorDate,
  classifyAllPRs,
  resolveArg,
  computeWindow,
  type PR,
  type Commit,
  type JiraTicket,
  type DateWindow,
} from "../date-filter";

const REPO_ROOT = path.resolve(__dirname, "..", "..", "..", "..");
const CUTOFF_SCRIPT = path.join(REPO_ROOT, "scripts", "_standup-cutoff.py");

/** Runs scripts/_standup-cutoff.py --json and returns the parsed payload. */
function runCutoff(opts: { now: string; arg?: string }): {
  window_start: string;
  window_end: string;
  window_start_epoch: number;
  covers: string;
  header_hint: string;
  arg_consumed: boolean;
  arg_kind: string;
} {
  const args = ["--json", "--now", opts.now];
  if (opts.arg !== undefined) {
    args.push("--arg", opts.arg);
  }
  const result = spawnSync("python3", [CUTOFF_SCRIPT, ...args], {
    encoding: "utf-8",
  });
  if (result.status !== 0) {
    throw new Error(`_standup-cutoff.py failed: ${result.stderr}`);
  }
  return JSON.parse(result.stdout);
}

// Window: Monday Jun 16 9AM EST to Tuesday Jun 17 midnight EST
// In UTC: Mon Jun 16 13:00Z to Tue Jun 17 03:59:59Z (EDT = UTC-4)
const WINDOW: DateWindow = {
  start: new Date("2026-06-16T13:00:00Z"),
  end: new Date("2026-06-17T03:59:59Z"),
};

// Wider window: Thu Jun 12 9AM to Mon Jun 16 midnight (3 working days)
const WIDE_WINDOW: DateWindow = {
  start: new Date("2026-06-12T13:00:00Z"),
  end: new Date("2026-06-17T03:59:59Z"),
};

function makePR(overrides: Partial<PR> = {}): PR {
  return {
    number: 1,
    title: "test PR",
    url: "https://github.com/cloudbeds/mfd/pull/1",
    state: "open",
    createdAt: "2026-06-16T15:00:00Z",
    repository: { name: "mfd" },
    ...overrides,
  };
}

function makeCommit(overrides: Partial<Commit> = {}): Commit {
  return {
    sha: "abc1234",
    message: "test commit",
    authorDate: "2026-06-16T15:00:00Z",
    committerDate: "2026-06-16T15:00:00Z",
    authorEmail: "andrew@cloudbeds.com",
    repository: "mfd",
    ...overrides,
  };
}

describe("PR date-window filtering", () => {
  it("includes PR created inside the window", () => {
    const pr = makePR({ createdAt: "2026-06-16T15:00:00Z" });
    expect(isPRInWindow(pr, WINDOW)).toBe(true);
  });

  it("excludes PR created before the window", () => {
    const pr = makePR({ createdAt: "2026-06-15T12:00:00Z" });
    expect(isPRInWindow(pr, WINDOW)).toBe(false);
  });

  it("excludes PR created after the window", () => {
    const pr = makePR({ createdAt: "2026-06-17T05:00:00Z" });
    expect(isPRInWindow(pr, WINDOW)).toBe(false);
  });

  it("PR merged in window but created before is EXCLUDED (creation-date rule)", () => {
    const pr = makePR({
      createdAt: "2026-06-10T12:00:00Z",
      mergedAt: "2026-06-16T18:00:00Z",
      updatedAt: "2026-06-16T18:00:00Z",
      state: "merged",
    });
    expect(isPRInWindow(pr, WINDOW)).toBe(false);
  });

  it("PR created in window but not yet merged is INCLUDED", () => {
    const pr = makePR({
      createdAt: "2026-06-16T14:00:00Z",
      state: "open",
      mergedAt: null,
    });
    expect(isPRInWindow(pr, WINDOW)).toBe(true);
  });

  it("PR created exactly at window start is included", () => {
    const pr = makePR({ createdAt: "2026-06-16T13:00:00Z" });
    expect(isPRInWindow(pr, WINDOW)).toBe(true);
  });

  it("PR created exactly at window end is included", () => {
    const pr = makePR({ createdAt: "2026-06-17T03:59:59Z" });
    expect(isPRInWindow(pr, WINDOW)).toBe(true);
  });

  it("PR created 1 second before window start is excluded", () => {
    const pr = makePR({ createdAt: "2026-06-16T12:59:59Z" });
    expect(isPRInWindow(pr, WINDOW)).toBe(false);
  });
});

describe("filterPRsByCreationDate batch", () => {
  it("splits PRs into in-window and filtered", () => {
    const prs = [
      makePR({ number: 1, createdAt: "2026-06-16T15:00:00Z" }),
      makePR({ number: 2, createdAt: "2026-06-10T12:00:00Z" }),
      makePR({ number: 3, createdAt: "2026-06-16T20:00:00Z" }),
      makePR({ number: 4, createdAt: "2026-06-18T12:00:00Z" }),
    ];
    const result = filterPRsByCreationDate(prs, WINDOW);
    expect(result.inWindow.map((p) => p.number)).toEqual([1, 3]);
    expect(result.filtered.map((p) => p.number)).toEqual([2, 4]);
  });

  it("handles empty array", () => {
    const result = filterPRsByCreationDate([], WINDOW);
    expect(result.inWindow).toEqual([]);
    expect(result.filtered).toEqual([]);
  });
});

describe("Commit date-window filtering", () => {
  it("uses author date, not committer date", () => {
    const commit = makeCommit({
      authorDate: "2026-06-16T15:00:00Z",
      committerDate: "2026-06-18T10:00:00Z",
    });
    expect(isCommitInWindow(commit, WINDOW)).toBe(true);
  });

  it("excludes commit whose author date is outside window even if committer date is inside", () => {
    const commit = makeCommit({
      authorDate: "2026-06-10T12:00:00Z",
      committerDate: "2026-06-16T15:00:00Z",
    });
    expect(isCommitInWindow(commit, WINDOW)).toBe(false);
  });

  it("includes commit at exact window boundary", () => {
    const commit = makeCommit({ authorDate: "2026-06-16T13:00:00Z" });
    expect(isCommitInWindow(commit, WINDOW)).toBe(true);
  });
});

describe("filterCommitsByAuthorDate batch", () => {
  it("correctly separates by author date", () => {
    const commits = [
      makeCommit({ sha: "a", authorDate: "2026-06-16T15:00:00Z" }),
      makeCommit({ sha: "b", authorDate: "2026-06-10T12:00:00Z" }),
      makeCommit({
        sha: "c",
        authorDate: "2026-06-10T12:00:00Z",
        committerDate: "2026-06-16T15:00:00Z",
      }),
    ];
    const result = filterCommitsByAuthorDate(commits, WINDOW);
    expect(result.inWindow.map((c) => c.sha)).toEqual(["a"]);
    expect(result.filtered.map((c) => c.sha)).toEqual(["b", "c"]);
  });
});

describe("PR classification (Bucket A vs B)", () => {
  it("classifies authored PR as Bucket A", () => {
    const pr = makePR({ author: { login: "andrew-s-faulkner" } });
    expect(classifyPR(pr, "andrew-s-faulkner", new Set())).toBe("bucket-a");
  });

  it("classifies review-only PR as Bucket B", () => {
    const pr = makePR({ author: { login: "someone-else" } });
    expect(classifyPR(pr, "andrew-s-faulkner", new Set())).toBe("bucket-b");
  });

  it("classifies PR with no author as Bucket B", () => {
    const pr = makePR({ author: undefined });
    expect(classifyPR(pr, "andrew-s-faulkner", new Set())).toBe("bucket-b");
  });

  it("classifyAllPRs separates buckets correctly", () => {
    const prs = [
      makePR({ number: 1, author: { login: "andrew-s-faulkner" } }),
      makePR({ number: 2, author: { login: "teammate" } }),
      makePR({ number: 3, author: { login: "andrew-s-faulkner" } }),
      makePR({ number: 4, author: { login: "other-person" } }),
    ];
    const result = classifyAllPRs(prs, "andrew-s-faulkner", new Set());
    expect(result.bucketA.map((p) => p.number)).toEqual([1, 3]);
    expect(result.bucketB.map((p) => p.number)).toEqual([2, 4]);
  });
});

describe("Jira ticket eligibility", () => {
  const userId = "712020:user-id";

  it("eligible: assigned to user with comment in window", () => {
    const ticket: JiraTicket = {
      key: "PAYM-100",
      summary: "Test ticket",
      status: "In Progress",
      assigneeAccountId: userId,
      updated: "2026-06-16T15:00:00Z",
      hasUserComment: true,
      hasUserWorklog: false,
      createdInWindow: false,
      referencedByBucketA: false,
    };
    expect(isJiraTicketEligible(ticket, userId)).toBe(true);
  });

  it("eligible: assigned to user and referenced by Bucket A PR", () => {
    const ticket: JiraTicket = {
      key: "PAYM-200",
      summary: "Test",
      status: "In Progress",
      assigneeAccountId: userId,
      updated: "2026-06-16T15:00:00Z",
      hasUserComment: false,
      hasUserWorklog: false,
      createdInWindow: false,
      referencedByBucketA: true,
    };
    expect(isJiraTicketEligible(ticket, userId)).toBe(true);
  });

  it("NOT eligible: assigned to user but no in-window activity", () => {
    const ticket: JiraTicket = {
      key: "PAYM-300",
      summary: "Stale ticket",
      status: "In Progress",
      assigneeAccountId: userId,
      updated: "2026-06-16T15:00:00Z",
      hasUserComment: false,
      hasUserWorklog: false,
      createdInWindow: false,
      referencedByBucketA: false,
    };
    expect(isJiraTicketEligible(ticket, userId)).toBe(false);
  });

  it("NOT eligible: has activity but assigned to someone else", () => {
    const ticket: JiraTicket = {
      key: "PAYM-400",
      summary: "Someone else's ticket",
      status: "In Progress",
      assigneeAccountId: "other-user",
      updated: "2026-06-16T15:00:00Z",
      hasUserComment: true,
      hasUserWorklog: true,
      createdInWindow: false,
      referencedByBucketA: true,
    };
    expect(isJiraTicketEligible(ticket, "other-user")).toBe(true);
    expect(isJiraTicketEligible(ticket, userId)).toBe(false);
  });

  it("eligible: user created ticket in window", () => {
    const ticket: JiraTicket = {
      key: "PAYM-500",
      summary: "New ticket",
      status: "To Do",
      assigneeAccountId: userId,
      updated: "2026-06-16T15:00:00Z",
      hasUserComment: false,
      hasUserWorklog: false,
      createdInWindow: true,
      referencedByBucketA: false,
    };
    expect(isJiraTicketEligible(ticket, userId)).toBe(true);
  });
});

describe("resolveArg", () => {
  // Monday Sep 14, 2026
  const monday = { y: 2026, m: 8, d: 14 };

  it("parses full day names", () => {
    expect(resolveArg("friday", monday)).toEqual({
      kind: "day",
      start: { y: 2026, m: 8, d: 12 }, // Saturday, the day after Fri Sep 11
    });
  });

  it("parses abbreviated day names", () => {
    expect(resolveArg("fri", monday)).toEqual({
      kind: "day",
      start: { y: 2026, m: 8, d: 12 },
    });
    expect(resolveArg("thu", monday)).toEqual({
      kind: "day",
      start: { y: 2026, m: 8, d: 11 }, // Friday, the day after Thu Sep 10
    });
    expect(resolveArg("thurs", monday)).toEqual({
      kind: "day",
      start: { y: 2026, m: 8, d: 11 },
    });
  });

  it("parses numeric days-back", () => {
    expect(resolveArg("3", monday)).toEqual({
      kind: "number",
      start: { y: 2026, m: 8, d: 11 },
    });
    expect(resolveArg("1", monday)).toEqual({
      kind: "number",
      start: { y: 2026, m: 8, d: 13 },
    });
  });

  it("parses an ISO date", () => {
    expect(resolveArg("2026-09-11", monday)).toEqual({
      kind: "iso-date",
      start: { y: 2026, m: 8, d: 11 },
    });
  });

  it("returns null for non-day, non-number, non-date text (blocker text)", () => {
    expect(resolveArg("blocked", monday)).toBeNull();
    expect(resolveArg("--dry-run", monday)).toBeNull();
    expect(resolveArg("hello", monday)).toBeNull();
  });

  it("returns null for zero or negative", () => {
    expect(resolveArg("0", monday)).toBeNull();
    expect(resolveArg("-1", monday)).toBeNull();
  });

  it("is case-insensitive", () => {
    expect(resolveArg("FRIDAY", monday)).toEqual({
      kind: "day",
      start: { y: 2026, m: 8, d: 12 },
    });
    expect(resolveArg("Mon", monday)).toEqual({
      // Same weekday as today resolves to the most recent Monday strictly
      // before today (7 days back), then the day after that (6 days back).
      kind: "day",
      start: { y: 2026, m: 8, d: 8 },
    });
  });

  it("defaults to the previous working day when absent", () => {
    expect(resolveArg(undefined, monday)).toEqual({
      kind: "default",
      start: { y: 2026, m: 8, d: 11 }, // Friday
    });
  });
});

describe("computeWindow", () => {
  it("Monday default: window starts Friday 00:00 Eastern (EDT)", () => {
    const now = new Date("2026-09-14T14:00:00Z"); // Mon 10:00 EDT
    const window = computeWindow(now);
    expect(window.start.toISOString()).toBe("2026-09-11T04:00:00.000Z");
    expect(window.end).toBe(now);
  });

  it("Tuesday default: window starts Monday 00:00 (yesterday)", () => {
    const now = new Date("2026-09-15T14:00:00Z"); // Tue 10:00 EDT
    const window = computeWindow(now);
    expect(window.start.toISOString()).toBe("2026-09-14T04:00:00.000Z");
  });

  it("winter (EST): midnight Eastern = 05:00 UTC", () => {
    const now = new Date("2026-01-15T15:00:00Z"); // Thu 10:00 EST
    const window = computeWindow(now);
    expect(window.start.toISOString()).toBe("2026-01-14T05:00:00.000Z");
  });

  it("day-name arg resolves against the given now", () => {
    const now = new Date("2026-09-14T14:00:00Z"); // Mon 10:00 EDT
    const window = computeWindow(now, "friday");
    expect(window.start.toISOString()).toBe("2026-09-12T04:00:00.000Z"); // Sat
  });

  it("DST spring-forward: N-day-back window spans the transition correctly", () => {
    const now = new Date("2026-03-08T15:00:00Z"); // Sun 10:00 EDT (post-transition)
    const window = computeWindow(now, "3");
    // Thu Mar 5, still EST -> 05:00 UTC
    expect(window.start.toISOString()).toBe("2026-03-05T05:00:00.000Z");
  });

  it("DST fall-back: N-day-back window spans the transition correctly", () => {
    const now = new Date("2026-11-02T15:00:00Z"); // Mon 10:00 EST (post-transition)
    const window = computeWindow(now, "3");
    // Fri Oct 30, still EDT -> 04:00 UTC
    expect(window.start.toISOString()).toBe("2026-10-30T04:00:00.000Z");
  });
});

describe("standup cutoff (scripts/_standup-cutoff.py)", () => {
  it("Monday default resolves to Friday 00:00", () => {
    const result = runCutoff({ now: "2026-09-14T10:00:00-04:00" });
    expect(result.window_start).toBe("2026-09-11T00:00:00-04:00");
    expect(result.header_hint).toBe("since Friday");
  });

  it("Tuesday default resolves to Monday 00:00 (yesterday)", () => {
    const result = runCutoff({ now: "2026-09-15T10:00:00-04:00" });
    expect(result.window_start).toBe("2026-09-14T00:00:00-04:00");
    expect(result.header_hint).toBe("yesterday");
  });

  it("Saturday default resolves to Friday 00:00", () => {
    const result = runCutoff({ now: "2026-09-12T10:00:00-04:00" });
    expect(result.window_start).toBe("2026-09-11T00:00:00-04:00");
  });

  it("Monday `friday` resolves to Saturday 00:00", () => {
    const result = runCutoff({ now: "2026-09-14T10:00:00-04:00", arg: "friday" });
    expect(result.window_start).toBe("2026-09-12T00:00:00-04:00");
  });

  it("Monday `thursday` resolves to Friday 00:00 (same as the default)", () => {
    const result = runCutoff({ now: "2026-09-14T10:00:00-04:00", arg: "thursday" });
    expect(result.window_start).toBe("2026-09-11T00:00:00-04:00");
  });

  it("Tuesday `wednesday` resolves to Thursday 00:00", () => {
    const result = runCutoff({ now: "2026-09-15T10:00:00-04:00", arg: "wednesday" });
    expect(result.window_start).toBe("2026-09-10T00:00:00-04:00");
  });

  it("`fri` and `FRIDAY` resolve the same as `friday`", () => {
    const fri = runCutoff({ now: "2026-09-14T10:00:00-04:00", arg: "fri" });
    const FRIDAY = runCutoff({ now: "2026-09-14T10:00:00-04:00", arg: "FRIDAY" });
    expect(fri.window_start).toBe("2026-09-12T00:00:00-04:00");
    expect(FRIDAY.window_start).toBe("2026-09-12T00:00:00-04:00");
  });

  it("`3` on a Monday resolves to Friday 00:00", () => {
    const result = runCutoff({ now: "2026-09-14T10:00:00-04:00", arg: "3" });
    expect(result.window_start).toBe("2026-09-11T00:00:00-04:00");
  });

  it("an ISO date resolves to midnight on that date", () => {
    const result = runCutoff({ now: "2026-09-17T00:58:00-04:00", arg: "2026-09-11" });
    expect(result.window_start).toBe("2026-09-11T00:00:00-04:00");
  });

  it("a day name equal to today's weekday resolves 7 days back, then +1 day", () => {
    // Monday + "monday": the most recent Monday strictly before today is
    // 7 days back; the window start is the day after that (6 days back).
    const result = runCutoff({ now: "2026-09-14T10:00:00-04:00", arg: "monday" });
    expect(result.window_start).toBe("2026-09-08T00:00:00-04:00");
  });

  it("Header hint is 'yesterday' for a one-working-day window", () => {
    const result = runCutoff({ now: "2026-09-17T00:58:00-04:00" }); // Thursday
    expect(result.header_hint).toBe("yesterday");
  });

  it("Header hint is 'since Friday' on a Monday", () => {
    const result = runCutoff({ now: "2026-09-14T10:00:00-04:00" });
    expect(result.header_hint).toBe("since Friday");
  });

  it("unrecognized token is blocker text: falls back to the default window", () => {
    const result = runCutoff({ now: "2026-09-17T00:58:00-04:00", arg: "blocked" });
    expect(result.arg_consumed).toBe(false);
    expect(result.arg_kind).toBe("default");
    expect(result.window_start).toBe("2026-09-16T00:00:00-04:00");
  });

  it("DST spring-forward and fall-back match the TS mirror", () => {
    const spring = runCutoff({ now: "2026-03-08T10:00:00-05:00", arg: "3" });
    expect(spring.window_start).toBe("2026-03-05T00:00:00-05:00");
    const fall = runCutoff({ now: "2026-11-02T10:00:00-05:00", arg: "3" });
    expect(fall.window_start).toBe("2026-10-30T00:00:00-04:00");
  });
});

describe("wide window (3 working days)", () => {
  it("includes PRs across all 3 days", () => {
    const prs = [
      makePR({ number: 1, createdAt: "2026-06-12T14:00:00Z" }),
      makePR({ number: 2, createdAt: "2026-06-13T18:00:00Z" }),
      makePR({ number: 3, createdAt: "2026-06-16T20:00:00Z" }),
      makePR({ number: 4, createdAt: "2026-06-11T12:00:00Z" }),
    ];
    const result = filterPRsByCreationDate(prs, WIDE_WINDOW);
    expect(result.inWindow.map((p) => p.number)).toEqual([1, 2, 3]);
    expect(result.filtered.map((p) => p.number)).toEqual([4]);
  });

  it("weekend commits are included if author date is in window", () => {
    const commits = [
      makeCommit({ sha: "a", authorDate: "2026-06-14T10:00:00Z" }),
      makeCommit({ sha: "b", authorDate: "2026-06-15T22:00:00Z" }),
    ];
    const result = filterCommitsByAuthorDate(commits, WIDE_WINDOW);
    expect(result.inWindow.map((c) => c.sha)).toEqual(["a", "b"]);
  });
});

describe("edge case: PR updated-but-not-created in window", () => {
  it("PR created last week, merged today, is NOT in today's window", () => {
    const pr = makePR({
      createdAt: "2026-06-09T12:00:00Z",
      mergedAt: "2026-06-16T18:00:00Z",
      updatedAt: "2026-06-16T18:00:00Z",
      state: "merged",
    });
    expect(isPRInWindow(pr, WINDOW)).toBe(false);
  });

  it("PR created last week, merged today, IS in wide window if creation is in range", () => {
    const pr = makePR({
      createdAt: "2026-06-13T12:00:00Z",
      mergedAt: "2026-06-16T18:00:00Z",
      state: "merged",
    });
    expect(isPRInWindow(pr, WIDE_WINDOW)).toBe(true);
  });
});

describe("edge case: rebased commits", () => {
  it("commit with old author date but new committer date uses author date", () => {
    const commit = makeCommit({
      authorDate: "2026-06-10T12:00:00Z",
      committerDate: "2026-06-16T15:00:00Z",
    });
    expect(isCommitInWindow(commit, WINDOW)).toBe(false);
  });

  it("commit with new author date but old committer date uses author date", () => {
    const commit = makeCommit({
      authorDate: "2026-06-16T15:00:00Z",
      committerDate: "2026-06-10T12:00:00Z",
    });
    expect(isCommitInWindow(commit, WINDOW)).toBe(true);
  });
});

describe("guard: no backslash-escaped f-string quotes (G1-G3 regression)", () => {
  // The G1-G3 defect was `f"{pr[\"number\"]}"` inside a python3 -c block: a
  // backslash-escaped quote inside an f-string expression is a SyntaxError
  // on Python 3.13, and `2>/dev/null || true` let it fail silently.
  it("standup.sh has no python3 -c block with an escaped quote inside an f-string", () => {
    const standupSh = fs.readFileSync(
      path.join(REPO_ROOT, "scripts", "standup.sh"),
      "utf-8",
    );
    expect(/f"[^\n]*\\"/.test(standupSh)).toBe(false);
  });

  it("every scripts/_standup-*.py file compiles", () => {
    const scriptsDir = path.join(REPO_ROOT, "scripts");
    const files = fs
      .readdirSync(scriptsDir)
      .filter((f: string) => f.startsWith("_standup-") && f.endsWith(".py"));
    expect(files.length).toBeGreaterThan(0);
    for (const file of files) {
      const result = spawnSync("python3", ["-m", "py_compile", path.join(scriptsDir, file)]);
      expect(result.status, `py_compile failed for ${file}: ${result.stderr}`).toBe(0);
    }
  });
});

const SLACK_DRAFT_SCRIPT = path.join(REPO_ROOT, "scripts", "_standup-slack-draft.py");
const STANDUP_POST_SCRIPT = path.join(REPO_ROOT, "scripts", "standup-post.sh");
const SLACK_DRAFT_FIXTURE = path.join(REPO_ROOT, "tests", "mock-data", "standup", "slack-draft");
const SLACK_DRAFT_EMPTY_FIXTURE = path.join(
  REPO_ROOT,
  "tests",
  "mock-data",
  "standup",
  "slack-draft-empty",
);
const COWORKERS_FIXTURE = path.join(
  REPO_ROOT,
  "tests",
  "mock-data",
  "standup",
  "coworkers-fixture.md",
);

/** Runs scripts/_standup-slack-draft.py against a fixture tmpdir and returns stdout. */
function runSlackDraft(opts: { tmpdir: string; headerHint: string }): string {
  const result = spawnSync(
    "python3",
    [
      SLACK_DRAFT_SCRIPT,
      "--tmpdir",
      opts.tmpdir,
      "--window-start",
      "2026-09-16T00:00:00-04:00",
      "--window-end",
      "2026-09-17T00:58:00-04:00",
      "--github-username",
      "andrew-s-faulkner",
      "--header-hint",
      opts.headerHint,
      "--coworkers",
      COWORKERS_FIXTURE,
    ],
    { encoding: "utf-8" },
  );
  if (result.status !== 0) {
    throw new Error(`_standup-slack-draft.py failed: ${result.stderr}`);
  }
  return result.stdout;
}

/** Extracts the '=== Paste into Slack ===' ... '=== End paste ===' body. */
function pasteBlock(draft: string): string {
  const match = draft.match(/=== Paste into Slack ===\n([\s\S]*?)\n=== End paste ===/);
  if (!match) {
    throw new Error("draft has no === Paste into Slack === block");
  }
  return match[1];
}

const FORBIDDEN_MARKUP = /<https?:\/\/[^|]*\||\*\*|^#|```|\[[^\]]*\]\(/m;

describe("slack draft", () => {
  it("wraps a paste-ready block in the paste markers", () => {
    const draft = runSlackDraft({ tmpdir: SLACK_DRAFT_FIXTURE, headerHint: "yesterday" });
    expect(draft).toContain("=== Slack Draft ===");
    expect(draft).toContain("=== Paste into Slack ===");
    expect(draft).toContain("=== End paste ===");
  });

  it("has no forbidden Slack markup anywhere in the paste block", () => {
    const block = pasteBlock(runSlackDraft({ tmpdir: SLACK_DRAFT_FIXTURE, headerHint: "yesterday" }));
    expect(FORBIDDEN_MARKUP.test(block)).toBe(false);
  });

  it("carries at most one bare link per bullet", () => {
    const block = pasteBlock(runSlackDraft({ tmpdir: SLACK_DRAFT_FIXTURE, headerHint: "yesterday" }));
    const bulletLines = block.split("\n").filter((line) => line.startsWith("• "));
    expect(bulletLines.length).toBeGreaterThan(0);
    for (const line of bulletLines) {
      const linkCount = (line.match(/https?:\/\//g) || []).length;
      expect(linkCount, `too many links in bullet: ${line}`).toBeLessThanOrEqual(1);
    }
  });

  it("labels the section from --header-hint, capitalized", () => {
    expect(pasteBlock(runSlackDraft({ tmpdir: SLACK_DRAFT_FIXTURE, headerHint: "yesterday" }))).toContain(
      "*Yesterday*",
    );
    expect(
      pasteBlock(runSlackDraft({ tmpdir: SLACK_DRAFT_FIXTURE, headerHint: "since Friday" })),
    ).toContain("*Since Friday*");
  });

  it("leads a Bucket A PR bullet with a squad reviewer's first name", () => {
    const block = pasteBlock(runSlackDraft({ tmpdir: SLACK_DRAFT_FIXTURE, headerHint: "yesterday" }));
    expect(block).toContain("Leandro: Changes requested for PAYM-12345");
  });

  it("adds a Reviews bullet listing Bucket B PRs by repo and number", () => {
    const block = pasteBlock(runSlackDraft({ tmpdir: SLACK_DRAFT_FIXTURE, headerHint: "yesterday" }));
    expect(block).toContain("• Reviews: repo2#501");
  });

  it("adds a standalone bullet for a qualifying ticket with no PR", () => {
    const block = pasteBlock(runSlackDraft({ tmpdir: SLACK_DRAFT_FIXTURE, headerHint: "yesterday" }));
    expect(block).toContain("PAYM-99999: Fix billing edge case");
    expect(block).toContain("PAYM-77777: Investigate flaky test");
  });

  it("does not headline a Bucket A PR that was neither created nor merged in the window", () => {
    const block = pasteBlock(runSlackDraft({ tmpdir: SLACK_DRAFT_FIXTURE, headerHint: "yesterday" }));
    const headline = block.split("*Today*")[0];
    expect(headline).not.toContain("PAYM-55555");
    expect(block).toContain("Continue PAYM-55555: PAYM-55555 old still-open work");
  });

  it("includes *Blockers* only when activity_slack_blockers.txt has content", () => {
    const withBlockers = pasteBlock(
      runSlackDraft({ tmpdir: SLACK_DRAFT_FIXTURE, headerHint: "yesterday" }),
    );
    expect(withBlockers).toContain("*Blockers*");
    expect(withBlockers).toContain("waiting on API access from platform team");

    const withoutBlockers = pasteBlock(
      runSlackDraft({ tmpdir: SLACK_DRAFT_EMPTY_FIXTURE, headerHint: "since Friday" }),
    );
    expect(withoutBlockers).not.toContain("*Blockers*");
  });

  it("degrades to placeholder bullets when the tmpdir has no data", () => {
    const block = pasteBlock(
      runSlackDraft({ tmpdir: SLACK_DRAFT_EMPTY_FIXTURE, headerHint: "since Friday" }),
    );
    expect(block).toContain("*Since Friday*");
    expect(block).toContain("Nothing new to report");
    expect(block).toContain("*Today*");
    expect(FORBIDDEN_MARKUP.test(block)).toBe(false);
  });
});

describe("standup-post", () => {
  /** Runs scripts/standup-post.sh --dry-run [file] with the given stdin. */
  function runPostDryRun(input: string, extraArgs: string[] = []) {
    return spawnSync(STANDUP_POST_SCRIPT, ["--dry-run", ...extraArgs], {
      input,
      encoding: "utf-8",
    });
  }

  it("prints a valid JSON payload and posts nothing on --dry-run", () => {
    const result = runPostDryRun(
      "*Yesterday*\n• Shipped X https://github.com/cloudbeds/x/pull/1\n",
    );
    expect(result.status).toBe(0);
    const payload = JSON.parse(result.stdout);
    expect(typeof payload.text).toBe("string");
  });

  it("wraps bare URLs in angle brackets for Slack webhook mrkdwn", () => {
    const result = runPostDryRun(
      "*Yesterday*\n• Shipped X https://github.com/cloudbeds/x/pull/1\n",
    );
    const payload = JSON.parse(result.stdout);
    expect(payload.text).toContain("<https://github.com/cloudbeds/x/pull/1>");
    expect(payload.text).not.toMatch(/[^<]https:\/\/github\.com\/cloudbeds\/x\/pull\/1/);
  });

  it("strips the paste markers before building the payload", () => {
    const input =
      "=== Paste into Slack ===\n*Yesterday*\n• X https://example.com\n=== End paste ===\n";
    const result = runPostDryRun(input);
    expect(result.status).toBe(0);
    const payload = JSON.parse(result.stdout);
    expect(payload.text).not.toContain("=== Paste into Slack ===");
    expect(payload.text).not.toContain("=== End paste ===");
  });

  it("exits non-zero with a clear message on empty input", () => {
    const result = runPostDryRun("");
    expect(result.status).not.toBe(0);
    expect(result.stderr).toMatch(/no content/i);
  });

  it("keeps *bold*, _italic_, and bullet syntax untouched", () => {
    const result = runPostDryRun("*Bold* and _italic_\n• bullet one\n");
    const payload = JSON.parse(result.stdout);
    expect(payload.text).toContain("*Bold*");
    expect(payload.text).toContain("_italic_");
    expect(payload.text).toContain("• bullet one");
  });
});
