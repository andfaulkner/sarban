import { describe, it, expect } from "vitest";
import {
  isPRInWindow,
  isCommitInWindow,
  classifyPR,
  isJiraTicketEligible,
  filterPRsByCreationDate,
  filterCommitsByAuthorDate,
  classifyAllPRs,
  parseDayArgument,
  computeCutoff9amEST,
  type PR,
  type Commit,
  type JiraTicket,
  type DateWindow,
} from "../date-filter";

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

describe("parseDayArgument", () => {
  it("parses full day names", () => {
    expect(parseDayArgument("friday")).toEqual({
      type: "day",
      dayName: "friday",
    });
    expect(parseDayArgument("Monday")).toEqual({
      type: "day",
      dayName: "monday",
    });
  });

  it("parses abbreviated day names", () => {
    expect(parseDayArgument("fri")).toEqual({
      type: "day",
      dayName: "friday",
    });
    expect(parseDayArgument("thu")).toEqual({
      type: "day",
      dayName: "thursday",
    });
    expect(parseDayArgument("thurs")).toEqual({
      type: "day",
      dayName: "thursday",
    });
  });

  it("parses numeric days-back", () => {
    expect(parseDayArgument("3")).toEqual({ type: "number", days: 3 });
    expect(parseDayArgument("1")).toEqual({ type: "number", days: 1 });
  });

  it("returns null for non-day, non-number text", () => {
    expect(parseDayArgument("blocked")).toBeNull();
    expect(parseDayArgument("--dry-run")).toBeNull();
    expect(parseDayArgument("hello")).toBeNull();
  });

  it("returns null for zero or negative", () => {
    expect(parseDayArgument("0")).toBeNull();
    expect(parseDayArgument("-1")).toBeNull();
  });

  it("is case-insensitive", () => {
    expect(parseDayArgument("FRIDAY")).toEqual({
      type: "day",
      dayName: "friday",
    });
    expect(parseDayArgument("Mon")).toEqual({
      type: "day",
      dayName: "monday",
    });
  });
});

describe("computeCutoff9amEST", () => {
  it("summer (EDT): 9 AM Eastern = 13:00 UTC", () => {
    const now = new Date("2026-06-16T15:00:00Z");
    const window = computeCutoff9amEST(now, 0);
    expect(window.start.toISOString()).toBe("2026-06-16T13:00:00.000Z");
    expect(window.end.toISOString()).toBe("2026-06-17T03:59:59.999Z");
  });

  it("winter (EST): 9 AM Eastern = 14:00 UTC", () => {
    const now = new Date("2026-01-15T15:00:00Z");
    const window = computeCutoff9amEST(now, 0);
    expect(window.start.toISOString()).toBe("2026-01-15T14:00:00.000Z");
    expect(window.end.toISOString()).toBe("2026-01-16T04:59:59.999Z");
  });

  it("daysBack shifts start but not end", () => {
    const now = new Date("2026-06-16T15:00:00Z");
    const window = computeCutoff9amEST(now, 3);
    expect(window.start.toISOString()).toBe("2026-06-13T13:00:00.000Z");
    expect(window.end.toISOString()).toBe("2026-06-17T03:59:59.999Z");
  });

  it("late-night UTC resolves to correct Eastern date", () => {
    // 2 AM UTC on Jun 17 = 10 PM EDT on Jun 16
    const now = new Date("2026-06-17T02:00:00Z");
    const window = computeCutoff9amEST(now, 0);
    expect(window.start.toISOString()).toBe("2026-06-16T13:00:00.000Z");
    expect(window.end.toISOString()).toBe("2026-06-17T03:59:59.999Z");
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
